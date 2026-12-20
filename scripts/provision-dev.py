"""Bootstrap shared dev from committed Compose files and SOPS values."""
import ipaddress
import json
import re
import runpy
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from dev_images import BASE, PINS, verify_branch

csk = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('csk'))))
REPO = 'chalmers-choir/csk-infra'
URL = 'https://github.com/' + REPO
BRANCH = 'refs/heads/dev'
HUB = 'csk-hub-dev'
NETWORK = 'csk-dev-database'
VOLUME = 'csk-dev-postgres-data'
HOST = 'dev-portal.chalmerssangkor.se'


def render(paths, read):
    # Portainer must interpolate the environment each time it deploys the saved file.
    with tempfile.TemporaryDirectory() as directory:
        command = ['docker', 'compose']
        for i, path in enumerate(paths):
            file = Path(directory) / f'{i}.yml'
            file.write_bytes(read(csk.ROOT / path))
            command.extend(['-f', str(file)])
        return subprocess.check_output(command + ['config', '--no-normalize', '--no-interpolate'],
                                       cwd=directory).decode()


def prepare(subnet):
    files = csk.templates('dev', 'HEAD')
    stacks = {}
    for name in ('postgres-dev', 'storage-dev', 'csk-hub-dev'):
        template = files[name]
        values, ignored, _ = csk.deployment_env(csk.encrypted_path('dev', template), template, 'HEAD')
        csk.check(not ignored, f'Unexpected keys in {name}')
        paths = [template.parent / 'compose.yml']
        if name != 'postgres-dev':
            paths.append(f'dev/{template.parent.name}/compose.yml')
        if name == 'csk-hub-dev':
            values['TRUSTED_PROXIES'] = values.get('TRUSTED_PROXIES') or subnet
        compose = render(paths, csk.committed)
        for key in re.findall(r'\$\{(\w+):\?', compose):
            csk.check(values.get(key), f'Missing {key} in {name}')
        stacks[name] = dict(name=name, stackFileContent=compose,
                            env=[dict(name=k, value=v) for k, v in values.items() if v])
        if name == HUB:
            del stacks[name]['stackFileContent']
            stacks[name].update(RepositoryURL=URL, RepositoryReferenceName=BRANCH,
                                ComposeFile=BASE, AdditionalFiles=[PINS],
                                RepositoryAuthentication=False, TLSSkipVerify=False,
                                AutoUpdate=dict(Webhook=str(uuid.uuid4()), ForceUpdate=False, ForcePullImage=False))
        if name == 'postgres-dev':
            csk.check(values['POSTGRES_VOLUME'] == VOLUME and values['DATABASE_NETWORK'] == NETWORK,
                      'Unexpected dev database resources')
            databases = values['DATABASES']
        elif name == 'storage-dev':
            buckets = values['STORAGE_BUCKETS']
        else:
            csk.check(values['PUBLIC_HOST'] == HOST and values['DATABASE_NETWORK'] == NETWORK
                      and values['TRAEFIK_ROUTER'] == name and values['EMAIL_MODE'] == 'log'
                      and values['S3_ENDPOINT'] == 'http://csk-dev-garage:3900'
                      and databases == f"csk_hub,{values['POSTGRES_PASSWORD']},{values['POSTGRES_APP_PASSWORD']}"
                      and buckets == f"csk-hub,{values['S3_ACCESS_KEY_ID']},{values['S3_SECRET_ACCESS_KEY']}",
                      'Check dev isolation and regenerate matching credentials')
    return stacks


def ensure_branch():
    def git(*args):
        return subprocess.check_output(['git', *args], text=True).strip()

    revision = git('rev-parse', 'HEAD')
    refs = {ref: sha for sha, ref in (line.split() for line in
            git('ls-remote', URL, 'refs/heads/main', BRANCH).splitlines())}
    csk.check(refs.get('refs/heads/main') == revision, 'Update to the merged csk-infra main first.')
    if BRANCH not in refs:
        csk.check(input('Create csk-infra dev from current main? Type yes: ') == 'yes', 'Cancelled')
        subprocess.run(['gh', 'api', '--silent', f'repos/{REPO}/git/refs', '-f', f'ref={BRANCH}',
                        '-f', f'sha={revision}'], check=True)
    git('fetch', '--no-tags', URL, BRANCH)
    dev = git('rev-parse', 'FETCH_HEAD')
    csk.check(git('show', f'{dev}:{BASE}') == git('show', f'HEAD:{BASE}'),
              'Review the differing dev Hub base before provisioning.')
    verify_branch(git('show', f'HEAD:{PINS}'), git('show', f'{dev}:{PINS}'))
    return dev


def webhook(stack):
    git = stack.get('GitConfig') or {}
    hook = (stack.get('AutoUpdate') or {}).get('Webhook', '')
    csk.check(git.get('URL', '').rstrip('/').removesuffix('.git') == URL
              and git.get('ReferenceName') == BRANCH and stack.get('EntryPoint') == BASE
              and stack.get('AdditionalFiles') == [PINS] and re.fullmatch(r'[0-9a-fA-F-]{36}', hook),
              'Expected Hub GitOps stack on dev with webhook. Inspect it in Portainer.')
    return hook


def wait_for_job(api, docker, project, service, timeout=300):
    job = f'{project}/{service}'
    print(f'Waiting for {job} to finish')
    labels = [f'com.docker.compose.project={project}', f'com.docker.compose.service={service}']
    query = urlencode({'all': 1, 'filters': json.dumps({'label': labels})})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        containers = api(f'{docker}/containers/json?{query}')
        csk.check(len(containers) <= 1, f'Multiple containers for {job}. Inspect the stack.')
        if containers:
            cid = containers[0]['Id']
            state = api(f'{docker}/containers/{cid}/json')['State']
            if state['Status'] == 'exited':
                csk.check(state['ExitCode'] == 0, f"{job} exited {state['ExitCode']}. Check its logs.")
                return
            csk.check(state['Status'] in ('created', 'running', 'restarting'),
                      f"{job} is {state['Status']}. Inspect the stack.")
        time.sleep(2)
    raise SystemExit(f'Timed out waiting for {job}. Check the container and its logs.')


def provision(api, endpoint, stacks, revision):
    docker = f'/endpoints/{endpoint}/docker'
    existing = {}
    for stack in api('/stacks'):
        name = stack['Name']
        if name in stacks:
            csk.check(name not in existing and stack['EndpointId'] == endpoint and stack['Type'] == 2
                      and (name == HUB or not stack.get('GitConfig')), f'Conflicting stack {name}')
            existing[name] = stack['Id']
            if name == HUB:
                hook = webhook(api(f"/stacks/{stack['Id']}"))
    networks = [n for n in api(docker + '/networks') if n['Name'] == NETWORK]
    csk.check(not networks or (len(networks) == 1 and networks[0]['Internal']
                               and networks[0]['Driver'] == 'bridge'), 'Unexpected dev network')
    volumes = api(docker + '/volumes').get('Volumes') or []
    matches = [v for v in volumes if v['Name'] == VOLUME]
    csk.check(not matches or (len(matches) == 1 and matches[0]['Driver'] == 'local'
                              and not matches[0].get('Options')), 'Unexpected dev volume')
    has_volume = bool(matches)
    print('Keep existing stacks:', ', '.join(existing) or 'none')
    print('Create missing resources:', ', '.join(
        ([NETWORK] if not networks else []) + ([VOLUME] if not has_volume else [])
        + [name for name in stacks if name not in existing]) or 'none')
    csk.check(input(f'Type yes to provision on endpoint {endpoint}: ') == 'yes', 'Cancelled')
    if not networks:
        api(docker + '/networks/create', method='POST',
            body=dict(Name=NETWORK, Driver='bridge', Internal=True, CheckDuplicate=True))
    if not has_volume:
        api(docker + '/volumes/create', method='POST', body=dict(Name=VOLUME))
    for name, payload in stacks.items():
        if name not in existing:
            if name == HUB:
                wait_for_job(api, docker, 'postgres-dev', 'provision')
                wait_for_job(api, docker, 'storage-dev', 'setup')
            mode = 'repository' if name == HUB else 'string'
            result = api(f'/stacks/create/standalone/{mode}?endpointId={endpoint}', method='POST', body=payload)
            sid = int(result['Id'])
            actual = api(f'/stacks/{sid}')
            csk.check(actual['Name'] == name and actual['EndpointId'] == endpoint
                      and actual['Type'] == 2 and (name == HUB or not actual.get('GitConfig'))
                      and csk.remote_env(actual) == csk.remote_env({'Env': payload['env']}),
                      f'Inspect {name} in Portainer before retrying')
            if name == HUB:
                hook = webhook(actual)
                csk.check(actual['GitConfig'].get('ConfigHash') == revision
                          and hook == payload['AutoUpdate']['Webhook'], 'Verify dev revision and webhook')
            existing[name] = sid
        print(f"{name} stack ID {existing[name]}")
    print(f'Check setup job logs and https://{HOST}/api/health')
    return hook


def main():
    host, api = csk.portainer_client()
    endpoints = api('/endpoints')
    for item in endpoints:
        print(host, item['Id'], item['Name'])
    endpoint = int(input('Docker endpoint ID: '))
    csk.check(endpoint in [e['Id'] for e in endpoints], 'Unknown endpoint')
    proxy = api(f'/endpoints/{endpoint}/docker/networks/traefik_proxy')
    subnets = [n['Subnet'] for n in proxy['IPAM']['Config']
               if n.get('Subnet') and ipaddress.ip_network(n['Subnet'], strict=False).version == 4]
    csk.check(len(subnets) == 1, 'Expected one Traefik IPv4 subnet')
    stacks = prepare(subnets[0])
    revision = ensure_branch()
    hook = provision(api, endpoint, stacks, revision)
    print(f'Create the dev environment in {REPO} and restrict it to main.')
    if input('Set or replace HUB_DEV_WEBHOOK in that environment? Type yes: ') == 'yes':
        subprocess.run(['gh', 'secret', 'set', 'HUB_DEV_WEBHOOK', '--env', 'dev', '-R', REPO],
                       input=f'https://{host}/api/stacks/webhooks/{hook}', text=True, check=True)
    print('Hub needs CSK_INFRA_TOKEN. For first setup run scripts/wizard-infra-token.sh --dev.')


if __name__ == '__main__':
    main()
