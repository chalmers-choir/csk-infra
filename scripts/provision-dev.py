"""Bootstrap shared dev from committed Compose files and SOPS values."""
import ipaddress
import re
import runpy
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

csk = SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('csk'))))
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
    pins = csk.committed(csk.ROOT / 'staging/csk-hub/compose.yml').decode()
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
            for target in ('api', 'web'):
                images = set(re.findall(rf'image: (ghcr.io/chalmers-choir/csk-hub-{target}:\S+@sha256:[a-f0-9]{{64}})', pins))
                csk.check(len(images) == 1, f'Expected one staging {target} pin')
                values[f'DEV_{target.upper()}_IMAGE'] = images.pop()
        compose = render(paths, csk.committed)
        for key in re.findall(r'\$\{(\w+):\?', compose):
            csk.check(values.get(key), f'Missing {key} in {name}')
        stacks[name] = dict(name=name, stackFileContent=compose,
                            env=[dict(name=k, value=v) for k, v in values.items() if v])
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


def provision(api, endpoint, stacks):
    docker = f'/endpoints/{endpoint}/docker'
    existing = {}
    for stack in api('/stacks'):
        name = stack['Name']
        if name in stacks:
            csk.check(name not in existing and stack['EndpointId'] == endpoint and stack['Type'] == 2
                      and not stack.get('GitConfig'), f'Conflicting stack {name}')
            existing[name] = stack['Id']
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
            result = api(f'/stacks/create/standalone/string?endpointId={endpoint}', method='POST', body=payload)
            sid = int(result['Id'])
            actual = api(f'/stacks/{sid}')
            csk.check(actual['Name'] == name and actual['EndpointId'] == endpoint
                      and actual['Type'] == 2 and not actual.get('GitConfig')
                      and csk.remote_env(actual) == csk.remote_env({'Env': payload['env']}),
                      f'Inspect {name} in Portainer before retrying')
            existing[name] = sid
        print(f"{name} stack ID {existing[name]}")
    print(f"Optional automatic deployment only: set DEV_STACK_ID={existing['csk-hub-dev']} in Hub's GitHub dev environment.")
    print(f'Check setup job logs and https://{HOST}/api/health')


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
    provision(api, endpoint, prepare(subnets[0]))


if __name__ == '__main__':
    main()
