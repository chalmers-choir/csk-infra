"""Bootstrap shared dev from committed Compose files and SOPS values."""
import argparse
import ipaddress
import os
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

from dev_images import APPS, verify_branch

csk = SimpleNamespace(**runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk')))
REPO = 'chalmers-choir/csk-infra'
URL = 'https://github.com/' + REPO
BRANCH = 'refs/heads/dev'
MAIN = 'refs/heads/main'
NETWORK = 'csk-dev-database'
VOLUME = 'csk-dev-postgres-data'
S3_HOST = 'dev-s3.chalmerssangkor.se'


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


def prepare(subnet, apps):
    files = csk.templates('dev', 'HEAD')
    stacks = {}
    for name in ['postgres-dev', 'storage-dev', *(key + '-dev' for key in apps)]:
        template = files[name]
        app = APPS.get(template.parent.name)
        values, ignored, _ = csk.deployment_env(csk.encrypted_path('dev', template), template, 'HEAD')
        csk.check(not ignored, f'Unexpected keys in {name}')
        branch, entry, extras = csk.stack_git_layout('dev', template.parent.relative_to(csk.ROOT))
        paths = [entry, *extras]
        if 'TRUSTED_PROXIES' in values and not values['TRUSTED_PROXIES']:
            values['TRUSTED_PROXIES'] = subnet
        compose = render(paths, csk.committed)
        for key in re.findall(r'\$\{(\w+):\?', compose):
            csk.check(values.get(key), f'Missing {key} in {name}')
        payload = dict(name=name, env=[dict(name=k, value=v) for k, v in values.items() if v],
                       RepositoryURL=URL, RepositoryReferenceName=f'refs/heads/{branch}',
                       ComposeFile=entry, AdditionalFiles=extras,
                       RepositoryAuthentication=False, TLSSkipVerify=False,
                       AutoUpdate=dict(ForceUpdate=False, ForcePullImage=False))
        if app:
            payload['AutoUpdate']['Webhook'] = str(uuid.uuid4())
        else:
            payload['AutoUpdate']['Interval'] = '1m'
        stacks[name] = payload
        if name == 'postgres-dev':
            csk.check(values['POSTGRES_VOLUME'] == VOLUME and values['DATABASE_NETWORK'] == NETWORK,
                      'Unexpected dev database resources')
            databases = values['DATABASES'].split()
        elif name == 'storage-dev':
            csk.check(values['S3_HOST'] == S3_HOST and values['TRAEFIK_ROUTER'] == name,
                      'Expected dev storage host and router')
            buckets = [','.join(entry.split(',')[:3]) for entry in values['STORAGE_BUCKETS'].split()]
        else:
            expected = {'PUBLIC_HOST': app.host, 'DATABASE_NETWORK': NETWORK, 'TRAEFIK_ROUTER': name,
                        'S3_ENDPOINT': 'https://' + S3_HOST}
            bucket = f"{app.name},{values['S3_ACCESS_KEY_ID']},{values['S3_SECRET_ACCESS_KEY']}"
            if app.name == 'chalmers-sangkor':
                expected['BOOKIE_URL'] = 'https://' + APPS['csk-bookie'].host
            if app.name == 'csk-bookie':
                expected.update(CHOIR_WEBSITE_URL='https://' + APPS['chalmers-sangkor'].host, MOLLIE_LIVE_API_KEY='')
            if app.name == 'csk-hub':
                expected['EMAIL_MODE'] = 'log'
            for key in values:
                if key.endswith('HUB_ISSUER'):
                    expected[key] = 'https://' + APPS['csk-hub'].host + '/api/auth'
                if key.endswith('CLIENT_ID'):
                    csk.check(bool(values[key]) == bool(values[key[:-2] + 'SECRET']), f'Incomplete client in {name}')
                    if not values[key]:
                        wizard = ('wizard-bookie-service-client.sh' if key == 'API_CLIENT_ID' else 'wizard-hub-clients.sh')
                        print(f'{name}: no {key}. Run scripts/setup/{wizard} --dev to enable it.')
            for key, value in expected.items():
                csk.check(values.get(key) == value, f'Check {key} in {name}')
            database = f"{app.database},{values['POSTGRES_PASSWORD']},{values['POSTGRES_APP_PASSWORD']}"
            csk.check(database in databases and bucket in buckets, f'Check dev DB and storage credentials for {name}')
    return stacks


def ensure_branch(apps):
    def git(*args, **kwargs):
        return subprocess.check_output(['git', *args], text=True, **kwargs).strip()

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
    missing = []
    for key in apps:
        app = APPS[key]
        template = git('show', f'HEAD:{app.pins}')
        if not git('ls-tree', dev, '--', app.pins):
            missing.extend([app.base, app.pins])
        else:
            csk.check(git('show', f'{dev}:{app.base}') == git('show', f'HEAD:{app.base}'),
                      f'Review the differing dev base for {key} before provisioning.')
            verify_branch(app, template, git('show', f'{dev}:{app.pins}'))
    if missing:
        print('Initialize these files on dev from main:', ', '.join(missing))
        csk.check(input('Push the missing app configurations to dev? Type yes: ') == 'yes', 'Cancelled')
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / 'index'))
            git('read-tree', dev, env=env)
            git('restore', '--source=HEAD', '--staged', '--', *missing, env=env)
            tree = git('write-tree', env=env)
            dev = git('commit-tree', tree, '-p', dev, '-m', 'Bootstrap missing shared dev apps')
            git('push', 'origin', f'{dev}:{BRANCH}')
            csk.check(git('ls-remote', URL, BRANCH) == f'{dev}\t{BRANCH}', 'Verify dev revision before provisioning')
    return dev


def webhook(stack, app):
    git = stack.get('GitConfig') or {}
    hook = (stack.get('AutoUpdate') or {}).get('Webhook', '')
    csk.check(git.get('URL', '').rstrip('/').removesuffix('.git') == URL
              and git.get('ReferenceName') == BRANCH and stack.get('EntryPoint') == app.base
              and stack.get('AdditionalFiles') == [app.pins] and re.fullmatch(r'[0-9a-fA-F-]{36}', hook),
              f'Expected {app.name} GitOps stack on dev with webhook. Inspect it in Portainer.')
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


def shared_update(name, current, payload):
    """Allow additions to the existing Hub dev stacks without rotating credentials."""
    old = csk.remote_env(current)
    desired = csk.remote_env({'Env': payload['env']})
    aggregate = 'DATABASES' if name == 'postgres-dev' else 'STORAGE_BUCKETS'
    changed = {key for key, value in desired.items() if old.get(key) != value}
    if not changed:
        return None
    allowed = {aggregate}
    if name == 'postgres-dev' and desired.get('BROWSER_ENABLED') == 'false' and old.get('BROWSER_ENABLED', 'false') == 'false':
        # A generated-but-disabled browser password must not block initial shared DEV setup.
        # Enabling the role or rotating a running role still requires explicit plan/apply.
        allowed.update(('BROWSER_ENABLED', 'BROWSER_PASSWORD'))
    if name == 'storage-dev' and old.get('S3_HOST') == 'csk-dev-garage':
        allowed.add('S3_HOST')
    entries = set(desired[aggregate].split())
    previous = set(old.get(aggregate, '').split())
    if name == 'storage-dev':
        # Compare the credential triples; existing settings may still carry legacy origins.
        # New entries must not introduce browser origins or replace an existing key/secret.
        csk.check(all(len(entry.split(',')) == 3 for entry in entries),
                  'Regenerate the DEV storage settings without legacy CORS origins.')
        previous = {','.join(entry.split(',')[:3]) for entry in previous}
    csk.check(changed <= allowed and old.get(aggregate) and previous <= entries,
              f'{name}: existing credentials differ. Review with scripts/csk portainer plan dev {name}.')
    return dict(RepositoryReferenceName=MAIN,
                Env=[dict(name=k, value=v) for k, v in {**old, **desired}.items()])


def verify_shared(stack, payload):
    git = stack.get('GitConfig') or {}
    if not git:
        raise SystemExit(f"{payload['name']} is still a pasted stack. Follow docs/dev.md to migrate it to Git.")
    csk.check(git.get('URL', '').rstrip('/').removesuffix('.git') == URL
              and git.get('ReferenceName') in (MAIN, 'main')
              and stack.get('EntryPoint') == payload['ComposeFile']
              and (stack.get('AdditionalFiles') or []) == payload['AdditionalFiles']
              and (stack.get('AutoUpdate') or {}).get('Interval') in ('1m', '1m0s', '5m', '5m0s'),
              f"Expected {payload['name']} GitOps stack on main with one- or five-minute polling. Inspect it in Portainer.")


def provision(api, endpoint, stacks, revision, main_revision):
    docker = f'/endpoints/{endpoint}/docker'
    existing, hooks, updates = {}, {}, {}
    for stack in api('/stacks'):
        name = stack['Name']
        if name not in stacks:
            continue
        app = APPS.get(name.removesuffix('-dev'))
        current = api(f"/stacks/{stack['Id']}")
        csk.check(name not in existing and current['Name'] == name
                  and current['EndpointId'] == endpoint and current['Type'] == 2,
                  f'Conflicting stack {name}')
        existing[name] = stack['Id']
        if app:
            hooks[app.name] = webhook(current, app)
        else:
            verify_shared(current, stacks[name])
            update = shared_update(name, current, stacks[name])
            if update:
                updates[name] = update
    networks = [n for n in api(docker + '/networks') if n['Name'] == NETWORK]
    csk.check(not networks or (len(networks) == 1 and networks[0]['Internal']
                               and networks[0]['Driver'] == 'bridge'), 'Unexpected dev network')
    volumes = api(docker + '/volumes').get('Volumes') or []
    matches = [v for v in volumes if v['Name'] == VOLUME]
    csk.check(not matches or (len(matches) == 1 and matches[0]['Driver'] == 'local'
                              and not matches[0].get('Options')), 'Unexpected dev volume')
    has_volume = bool(matches)
    print('Keep existing stacks:', ', '.join(sorted(existing.keys() - updates.keys())) or 'none')
    if updates:
        print('Redeploy with committed Compose and updated dev settings:', ', '.join(updates))
    if 'storage-dev' in updates or 'storage-dev' not in existing:
        print(f'Enable HTTPS on {S3_HOST} for all private app buckets.')
    print('Create missing resources:', ', '.join(
        ([NETWORK] if not networks else []) + ([VOLUME] if not has_volume else [])
        + [name for name in stacks if name not in existing]) or 'none')
    csk.check(input(f'Type yes to provision on endpoint {endpoint}: ') == 'yes', 'Cancelled')
    if not networks:
        api(docker + '/networks/create', method='POST',
            body=dict(Name=NETWORK, Driver='bridge', Internal=True, CheckDuplicate=True))
    if not has_volume:
        api(docker + '/volumes/create', method='POST', body=dict(Name=VOLUME))
    checked = False
    changed_shared = set(updates)
    for name, payload in stacks.items():
        app = APPS.get(name.removesuffix('-dev'))
        if name in updates:
            sid = existing[name]
            body = updates[name]
            api(f'/stacks/{sid}/git/redeploy?endpointId={endpoint}', method='PUT', body=body)
            actual = csk.settled(api, f'/stacks/{sid}')
            verify_shared(actual, payload)
            csk.check(csk.remote_env(actual) == csk.remote_env({'Env': body['Env']})
                      and actual['Status'] == csk.ACTIVE, f'Inspect {name} after update')
        if name not in existing:
            if app and not checked:
                wait_for_job(api, docker, 'postgres-dev', 'provision')
                wait_for_job(api, docker, 'storage-dev', 'setup')
                checked = True
            result = api(f'/stacks/create/standalone/repository?endpointId={endpoint}', method='POST', body=payload)
            sid = int(result['Id'])
            actual = api(f'/stacks/{sid}')
            csk.check(actual['Name'] == name and actual['EndpointId'] == endpoint
                      and actual['Type'] == 2
                      and csk.remote_env(actual) == csk.remote_env({'Env': payload['env']}),
                      f'Inspect {name} in Portainer before retrying')
            if app:
                hooks[app.name] = webhook(actual, app)
                csk.check(actual['GitConfig'].get('ConfigHash') == revision
                          and hooks[app.name] == payload['AutoUpdate']['Webhook'], 'Verify dev revision and webhook')
            else:
                verify_shared(actual, payload)
                csk.check(actual['GitConfig'].get('ConfigHash') == main_revision, 'Verify shared DEV main revision')
                changed_shared.add(name)
            existing[name] = sid
        print(f"{name} stack ID {existing[name]}")
    if changed_shared and not checked:
        for project, service in [('postgres-dev', 'provision'), ('storage-dev', 'setup')]:
            if project in changed_shared:
                wait_for_job(api, docker, project, service)
    return hooks


def secret_names(repo, *flags):
    result = subprocess.run(['gh', 'secret', 'list', '-R', repo, *flags, '--json', 'name'],
                            text=True, capture_output=True)
    if result.returncode:
        return None
    return {item['name'] for item in json.loads(result.stdout)}


def token_status(app):
    names = secret_names('chalmers-choir/' + app)
    if names is None:
        print(f'{app}: cannot check CSK_INFRA_TOKEN. Verify gh access and Actions secrets.')
    elif 'CSK_INFRA_TOKEN' in names:
        print(f'{app}: CSK_INFRA_TOKEN is already configured.')
    else:
        print(f'{app}: CSK_INFRA_TOKEN not listed. Check inherited organization secrets. '
              f'If absent, run scripts/setup/wizard-infra-token.sh --dev {app}.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('apps', nargs='*', help='App names, default all: ' + ', '.join(APPS))
    args = parser.parse_args()
    csk.check(set(args.apps) <= APPS.keys(), 'Valid app names: ' + ', '.join(APPS))
    apps = [key for key in APPS if not args.apps or key in args.apps]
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
    stacks = prepare(subnets[0], apps)
    revision = ensure_branch(apps)
    main_revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    hooks = provision(api, endpoint, stacks, revision, main_revision)
    configured = secret_names(REPO, '--env', 'dev')
    if configured is None:
        print(f'Cannot list secrets. Verify the dev environment in {REPO} and restrict it to main.')
    for key in apps:
        app = APPS[key]
        token_status(key)
        verb = 'Replace existing' if configured and app.webhook in configured else 'Set or replace'
        if input(f'{verb} {app.webhook} in infra dev? Type yes: ') == 'yes':
            subprocess.run(['gh', 'secret', 'set', app.webhook, '--env', 'dev', '-R', REPO],
                           input=f'https://{host}/api/stacks/webhooks/{hooks[key]}', text=True, check=True)
        print(f'Check https://{app.host}/api/health and sign-in.')


if __name__ == '__main__':
    main()
