"""Portainer's side of wizard-portainer-stack.sh, which asks the questions."""
import argparse
import ipaddress
import re
import runpy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

csk = SimpleNamespace(**runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk')))
CANCELLED = 10
# The variable with the public address, for the shared stacks that don't call it S3_HOST.
HOST_KEYS = {'observability': 'GRAFANA_HOST', 'mailpit': 'MAILPIT_HOST', 'drizzle-gateway': 'GATEWAY_HOST'}


def check(_):
    _, api = csk.portainer_client()
    print(f"Connected to Portainer. Found {len(api('/endpoints'))} endpoint(s).")


def stacks(args):
    for name in csk.templates(args.environment, args.revision):
        print(name)


def missing(args):
    _, api = csk.portainer_client()
    matches = [str(stack.get('EndpointId')) for stack in api('/stacks') if stack.get('Name') == args.name]
    if matches:
        print('Stack already exists on Portainer endpoint(s): ' + ', '.join(matches))
        sys.exit(1)


def endpoints(_):
    _, api = csk.portainer_client()
    for endpoint in api('/endpoints'):
        print(f"{endpoint['Id']}\t{endpoint['Name']}\t{endpoint.get('URL', '')}")


def traefik_subnet(api, endpoint):
    network = api(f'/endpoints/{endpoint}/docker/networks/traefik_proxy')
    csk.check(network.get('Name') == 'traefik_proxy', 'Could not confirm traefik_proxy on the selected endpoint.')
    subnets = [item['Subnet'] for item in (network.get('IPAM') or {}).get('Config', []) if item.get('Subnet')]
    ipv4 = [subnet for subnet in subnets if ipaddress.ip_network(subnet, strict=False).version == 4]
    csk.check(len(ipv4) == 1, 'Expected one IPv4 subnet on the selected traefik_proxy network.')
    return ipv4[0]


def create(args):
    environment, name, endpoint_id = args.environment, args.name, args.endpoint
    repository, branch, revision, host = args.repository, args.branch, args.revision, args.host
    _, api = csk.portainer_client()
    template = csk.templates(environment, revision)[name]
    encrypted = csk.encrypted_path(environment, template)
    values, ignored, _ = csk.deployment_env(encrypted, template, revision)
    allowed = csk.parse_env(csk.committed(template, revision).decode('utf8'), template.name)
    compose = template.parent / 'compose.yml'
    additional = []
    if template.relative_to(csk.ROOT).parts[0] == 'base':
        additional.append(csk.ROOT / environment / template.parent.name / 'compose.yml')
    if environment == 'staging' and template.parent.name == 'drizzle-gateway':
        additional.append(template.parent / 'compose.staging.yml')
    if host:
        key = 'PUBLIC_HOST' if template.relative_to(csk.ROOT).parts[0] == 'base' else HOST_KEYS.get(template.parent.name, 'S3_HOST')
        csk.check(values.get(key) == host, f'{key} does not match {host}. Review DNS and stack settings.')
        print(f'Public hostname: {host}')
    if template.parent.name == 'drizzle-gateway':
        expected = {
            'production': ('csk-database', 'csk_browser_readonly', 'PRODUCTION'),
            'staging': ('csk-staging-database', 'csk_browser_staging', 'STAGING'),
        }[environment]
        csk.check(tuple(values.get(key) for key in ('DATABASE_NETWORK', 'GATEWAY_DATABASE_ROLE', 'GATEWAY_DATABASE_LABEL')) == expected,
                  'Unexpected database network, role or label for Gateway.')
        csk.check(environment == 'staging' or not values.get('DEV_BROWSER_PASSWORD'),
                  'DEV browser credentials are only permitted in the staging Gateway.')
    required = set()
    for path in [compose, *additional]:
        required.update(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*):\?',
                                   csk.committed(path, revision).decode('utf8')))

    if environment == 'staging' and 'TRUSTED_PROXIES' in allowed and not values.get('TRUSTED_PROXIES'):
        values['TRUSTED_PROXIES'] = traefik_subnet(api, endpoint_id)
        print('Loaded TRUSTED_PROXIES from the selected endpoint’s traefik_proxy network.')

    missing = sorted(key for key in required if not values.get(key))
    csk.check(not missing, 'Missing required Compose variable(s): ' + ', '.join(missing))
    if ignored:
        print('Ignored undeclared environment keys:', ', '.join(ignored))

    payload = {
        'Name': name,
        'RepositoryURL': repository,
        'RepositoryReferenceName': branch,
        'ComposeFile': compose.relative_to(csk.ROOT).as_posix(),
        'AdditionalFiles': [path.relative_to(csk.ROOT).as_posix() for path in additional],
        'RepositoryAuthentication': False,
        'TLSSkipVerify': False,
        'Env': [{'name': key, 'value': value} for key, value in values.items()],
        'AutoUpdate': {'Interval': '5m', 'ForceUpdate': False, 'ForcePullImage': False},
    }
    if template.parent.name == 'drizzle-gateway':
        # On-demand: a later Git push must not restart a stopped database page.
        payload.pop('AutoUpdate')
    print(f'Stack: {name} on endpoint {endpoint_id}')
    polling = 'every five minutes' if 'AutoUpdate' in payload else 'disabled (on-demand stack)'
    print(f'Repository: {repository} ({branch} at {revision}); GitOps polling: {polling}')
    print('Compose path:', payload['ComposeFile'])
    for path in payload['AdditionalFiles']:
        print('Additional Compose path:', path)
    answer = input(f'Create {name} with its {len(values)} environment values? [y/N] ')
    if answer.strip().lower() not in ('y', 'yes'):
        print('Stopped without creating the stack.')
        sys.exit(CANCELLED)

    # Keep branch-based polling and verify the commit fetched during creation.
    remote = subprocess.run(['git', 'ls-remote', '--exit-code', repository, branch],
                            cwd=csk.ROOT, capture_output=True, text=True)
    csk.check(remote.returncode == 0 and remote.stdout.strip() == f'{revision}\t{branch}',
              'Could not confirm main is still at the reviewed revision. Restart the wizard.')

    try:
        created = api(f'/stacks/create/standalone/repository?endpointId={endpoint_id}', method='POST', body=payload)
    except (OSError, ValueError):
        raise SystemExit('Portainer did not confirm creation. Inspect Portainer before retrying.') from None
    sid = created.get('Id')
    csk.check(isinstance(sid, int) and sid > 0, 'Portainer returned no valid stack ID. Inspect Portainer.')
    try:
        actual = api(f'/stacks/{sid}?endpointId={endpoint_id}')
    except (Exception, SystemExit):
        raise SystemExit(f'Stack was created (ID {sid}), but verification failed. Inspect Portainer before retrying.') from None
    actual_env = {item['name']: item['value'] for item in (actual.get('Env') or [])}
    git = actual.get('GitConfig') or {}
    csk.check(git.get('ConfigHash') == revision,
              f'Stack was created (ID {sid}), but Portainer did not confirm the reviewed revision. Inspect Portainer.')
    if (actual.get('Name') != name or actual.get('EndpointId') != endpoint_id
        or actual.get('EntryPoint') != payload['ComposeFile']
        or (actual.get('AdditionalFiles') or []) != payload['AdditionalFiles']
        or actual_env != values
        or (git.get('URL') or '').rstrip('/') != repository
        or git.get('ReferenceName') not in (branch, 'main')):
        raise SystemExit(f'Stack was created (ID {sid}), but its stored configuration did not match. Inspect Portainer.')
    print(f'Created and verified {name} (stack ID {sid}); Portainer is deploying it from Git.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for function, names in [(check, []), (stacks, ['environment', 'revision']), (missing, ['name']), (endpoints, []),
                            (create, ['environment', 'name', 'endpoint', 'repository', 'branch', 'revision', 'host'])]:
        command = commands.add_parser(function.__name__)
        command.set_defaults(function=function)
        for name in names:
            command.add_argument(name, type=int if name == 'endpoint' else str)
    args = parser.parse_args()
    args.function(args)


if __name__ == '__main__':
    main()
