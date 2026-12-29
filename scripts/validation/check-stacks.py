#!/usr/bin/env python3
"""Check every stack's Compose files the way Portainer reads them. Needs docker compose.

- Each infrastructure/ stack is valid on its own; the shared DEV storage overlay is checked independently and merged.
- Each app's base file is valid merged with each of its pins files, as Portainer deploys it, and on
  its own, because Portainer checks each file separately before merging them (docs/architecture.md).
- Every app with files refuses a missing or empty S3_ENDPOINT, so no stack falls back to production's storage.
- Every app with a database has a migrate service that runs `bun run db:migrate`, the command every
  such image provides.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WITHOUT_DATA = {'csk-ops'}  # apps with no database and no files
MIGRATE = 'command: ["bun", "run", "db:migrate"]'


def compose(files, variables, *flags):
    with tempfile.NamedTemporaryFile('w', suffix='.env') as env:
        env.writelines(f'{key}={value}\n' for key, value in variables.items())
        env.flush()
        command = ['docker', 'compose', '--env-file', env.name]
        for file in files:
            command += ['-f', file]
        return subprocess.run([*command, 'config', *flags], cwd=ROOT, capture_output=True, text=True)


def placeholders(folder):
    """A value for every variable the example lists, so that ${NAME:?} doesn't stop the check."""
    example = (ROOT / folder / 'stack.env.example').read_text()
    return {key: 'placeholder' for key in re.findall(r'^([A-Za-z_][A-Za-z0-9_]*)=', example, re.MULTILINE)}


def invalid(files, variables):
    result = compose(files, variables, '--quiet')
    return (result.stdout + result.stderr).strip() or 'invalid' if result.returncode else ''


def gateway_problem():
    base = 'infrastructure/drizzle-gateway/compose.yml'
    overlay = 'infrastructure/drizzle-gateway/compose.staging.yml'
    variables = placeholders('infrastructure/drizzle-gateway')
    production = {**variables, 'DATABASE_NETWORK': 'csk-database'}
    staging = {**variables, 'DATABASE_NETWORK': 'csk-staging-database'}
    if invalid([overlay], staging):
        return 'staging Gateway overlay is not independently valid'
    prod_result = compose([base], production, '--format', 'json')
    test_result = compose([base, overlay], staging, '--format', 'json')
    if prod_result.returncode or test_result.returncode:
        return 'unable to render both Gateway stacks'
    prod_config, test_config = (json.loads(result.stdout) for result in (prod_result, test_result))
    prod, test = (config['services']['gateway'] for config in (prod_config, test_config))
    if prod['image'] != test['image']:
        return 'staging uses a different Gateway image'
    entrypoint = prod.get('entrypoint', [])
    if (len(entrypoint) != 3 or entrypoint[:2] != ['bun', '-e'] or
            'const LIFETIME_MS = 60 * 60 * 1000;' not in entrypoint[2] or
            'const SHUTDOWN_GRACE_MS = 5 * 1000;' not in entrypoint[2] or
            test.get('entrypoint') != entrypoint or
            any(service.get('restart') != 'no' or service.get('init') is not True for service in (prod, test))):
        return 'Gateway must stop after one hour and not restart automatically'
    if set(prod['networks']) != {'gateway', 'database'} or set(test['networks']) != {'gateway', 'database', 'dev_database'}:
        return 'Gateway network isolation changed'
    if (prod_config['networks']['database']['name'] != 'csk-database' or
            test_config['networks']['database']['name'] != 'csk-staging-database' or
            test_config['networks']['dev_database']['name'] != 'csk-dev-database'):
        return 'Gateway database networks are wrong'
    retired = {'BROWSER_PASSWORD', 'DEV_BROWSER_PASSWORD', 'GATEWAY_DATABASE_ROLE', 'GATEWAY_DATABASE_LABEL'}
    for config in (prod_config, test_config):
        for service in config['services'].values():
            env = service.get('environment', {})
            if retired & env.keys() or any(key.startswith('DATABASE_URL') for key in env):
                return 'Gateway receives automatic database credentials'
        gateway = config['services']['gateway']
        if gateway.get('environment', {}).get('STORE_PATH') != '/app' or '/app' not in gateway.get('tmpfs', []):
            return 'Gateway connections must be stored only in tmpfs'
    return ''


def endpoint_problem(file, variables):
    without = {key: value for key, value in variables.items() if key != 'S3_ENDPOINT'}
    if compose([file], without).returncode == 0:
        return 'accepts a missing S3_ENDPOINT'
    if compose([file], {**without, 'S3_ENDPOINT': ''}).returncode == 0:
        return 'accepts an empty S3_ENDPOINT'
    result = compose([file], {**without, 'S3_ENDPOINT': 'https://explicit.example'})
    if set(re.findall(r'^ *S3_ENDPOINT: *(.*)$', result.stdout, re.MULTILINE)) != {'https://explicit.example'}:
        return "doesn't pass on S3_ENDPOINT"
    return ''


def mailpit_problem(app, tier):
    variables = placeholders(f'base/{app}')
    files = [f'base/{app}/compose.yml', f'{tier}/{app}/compose.yml']
    result = compose(files, variables, '--format', 'json')
    if result.returncode:
        return 'unable to render Mailpit configuration'
    env = json.loads(result.stdout)['services']['api']['environment']
    expected = {
        'EMAIL_MODE': 'smtp', 'SMTP_HOST': 'mailpit', 'SMTP_PORT': '1025',
        'SMTP_TLS': 'plaintext', 'SMTP_USERNAME': '', 'SMTP_PASSWORD': '',
    }
    return '' if all(env.get(key) == value for key, value in expected.items()) else 'unsafe Mailpit settings'


def hub_dev_seed_problem():
    """The DEV reset seed needs validated Hub runtime metadata and the same Message keys."""
    variables = placeholders('base/csk-hub')
    base = 'base/csk-hub/compose.yml'
    origin = 'https://dev-portal.chalmerssangkor.se'
    pair = json.dumps({'clientId': 'fixture-dev-id', 'clientSecret': 'fixture-dev-secret'}, separators=(',', ':'))
    variables.update(PUBLIC_HOST='dev-portal.chalmerssangkor.se', DATABASE_NETWORK='csk-dev-database',
                     S3_ENDPOINT='https://dev-s3.chalmerssangkor.se', BETTER_AUTH_SECRET='fixture-auth-secret',
                     MESSAGE_ENCRYPTION_KEYS='a' * 64, DEMO_OPS_SERVICE_CLIENT=pair)
    result = compose([base, 'dev/csk-hub/compose.yml'], variables, '--format', 'json')
    if result.returncode:
        return 'unable to render Hub DEV Compose files'
    services = json.loads(result.stdout)['services']
    migrate, api = (services[name]['environment'] for name in ('migrate', 'api'))
    for name, expected in {'APP_ORIGIN': origin, 'ENVIRONMENT': 'development',
                           'BETTER_AUTH_SECRET': variables['BETTER_AUTH_SECRET'],
                           'MESSAGE_ENCRYPTION_KEYS': variables['MESSAGE_ENCRYPTION_KEYS']}.items():
        if migrate.get(name) != expected or api.get(name) != expected:
            return f'Hub demo seed and API must share {name}'
    if migrate.get('DEMO_OPS_SERVICE_CLIENT') != pair or any(
            'DEMO_OPS_SERVICE_CLIENT' in service.get('environment', {})
            for name, service in services.items() if name != 'migrate'):
        return 'Hub DEV Ops seed credentials must reach only migrate'
    blank = compose([base, 'dev/csk-hub/compose.yml'], {**variables, 'DEMO_OPS_SERVICE_CLIENT': ''}, '--format', 'json')
    if blank.returncode or json.loads(blank.stdout)['services']['migrate']['environment'].get('DEMO_OPS_SERVICE_CLIENT') != '':
        return 'Hub DEV Ops seed credentials must be optional'
    if migrate.get('S3_ENDPOINT') != 'http://csk-dev-garage:3900':
        return 'Hub DEV reset must use its private Garage endpoint'
    # Non-DEV migration jobs must not receive the runtime's additional settings.
    for tier in ('staging', 'production'):
        result = compose([base, f'{tier}/csk-hub/compose.yml'], variables, '--format', 'json')
        if result.returncode:
            return f'unable to render Hub {tier} Compose files'
        services = json.loads(result.stdout)['services']
        if any('DEMO_OPS_SERVICE_CLIENT' in service.get('environment', {}) for service in services.values()):
            return f'Hub {tier} received DEV-only Ops seed credentials'
        environment = services['migrate']['environment']
        if {'APP_ORIGIN', 'BETTER_AUTH_SECRET', 'MESSAGE_ENCRYPTION_KEYS'} & environment.keys():
            return f'Hub {tier} migration job received runtime settings'
    return ''


def hub_staging_smtp_problem():
    """Staging Hub must honour its configured SMTP values rather than the Mailpit override."""
    settings = {
        'EMAIL_MODE': 'smtp',
        'SMTP_HOST': 'smtp.example.test',
        'SMTP_PORT': '587',
        'SMTP_USER': 'sender@example.test',
        'SMTP_PASSWORD': 'test-only-password',
        'SMTP_FROM': 'sender@example.test',
    }
    variables = {**placeholders('base/csk-hub'), **settings}
    result = compose(['base/csk-hub/compose.yml', 'staging/csk-hub/compose.yml'], variables, '--format', 'json')
    if result.returncode:
        return 'unable to render Hub staging Compose files'
    environment = json.loads(result.stdout)['services']['api']['environment']
    expected = {key if key != 'SMTP_USER' else 'SMTP_USERNAME': value for key, value in settings.items()}
    return '' if all(environment.get(key) == value for key, value in expected.items()) else 'does not honour SMTP settings'


def mailpit_oauth_problem():
    """Use only GitHub OAuth for the private inbox socket, never the SMTP network or a password."""
    folder = 'infrastructure/mailpit'
    file = f'{folder}/compose.yml'
    variables = {**placeholders(folder), 'MAILPIT_HOST': 'mailpit.example.test',
                 'MAILPIT_COOKIE_SECRET': '0123456789abcdef0123456789abcdef'}
    for required in ('MAILPIT_GITHUB_CLIENT_ID', 'MAILPIT_GITHUB_CLIENT_SECRET', 'MAILPIT_COOKIE_SECRET'):
        for value in (None, ''):
            missing = {key: current for key, current in variables.items() if key != required}
            if value is not None:
                missing[required] = value
            if compose([file], missing).returncode == 0:
                return f'accepts missing or empty {required}'
    result = compose([file], variables, '--format', 'json')
    if result.returncode:
        return 'unable to render Mailpit configuration'
    services = json.loads(result.stdout)['services']
    if set(services) != {'mailpit', 'proxy'}:
        return 'unexpected inbox service'
    inbox, proxy = services['mailpit'], services['proxy']
    env = proxy['environment']
    expected = {
        'OAUTH2_PROXY_PROVIDER': 'github',
        'OAUTH2_PROXY_GITHUB_ORG': 'chalmers-choir',
        'OAUTH2_PROXY_GITHUB_TEAM': 'webmasters-active',
        'OAUTH2_PROXY_SCOPE': 'user:email read:org',
        'OAUTH2_PROXY_CODE_CHALLENGE_METHOD': 'S256',
        'OAUTH2_PROXY_COOKIE_NAME': '__Host-csk-mailpit-github',
        'OAUTH2_PROXY_COOKIE_SECURE': 'true',
        'OAUTH2_PROXY_COOKIE_HTTPONLY': 'true',
        'OAUTH2_PROXY_COOKIE_EXPIRE': '4h',
        'OAUTH2_PROXY_COOKIE_REFRESH': '0s',
        'OAUTH2_PROXY_UPSTREAMS': 'unix:///inbox/mailpit.sock',
        'OAUTH2_PROXY_REDIRECT_URL': 'https://mailpit.example.test/oauth2/callback',
    }
    bypasses = ('OAUTH2_PROXY_HTPASSWD', 'OAUTH2_PROXY_GITHUB_USER', 'OAUTH2_PROXY_GITHUB_REPO',
                'OAUTH2_PROXY_GITHUB_TOKEN', 'OAUTH2_PROXY_SKIP_AUTH', 'OAUTH2_PROXY_SKIP_JWT',
                'OAUTH2_PROXY_TRUSTED_IP')
    if any(env.get(key) != value for key, value in expected.items()) or any(
            key.startswith(bypasses) for key in env):
        return 'unsafe inbox OAuth settings'
    if inbox.get('ports') or inbox.get('labels', {}).get('traefik.enable') == 'true':
        return 'inbox is publicly routed'
    if inbox['environment'].get('MP_UI_BIND_ADDR') != 'unix:/inbox/mailpit.sock:666':
        return 'inbox UI is not bound to its private socket'
    if set(inbox['networks']) != {'dev', 'staging'} or set(proxy['networks']) != {'traefik_proxy'}:
        return 'inbox SMTP and public networks are no longer isolated'
    # Validate the actual pinned proxy's flag parser, with disposable values and no network.
    flags = [flag for key, value in env.items() for flag in ('--env', f'{key}={value}')]
    check = subprocess.run(['docker', 'run', '--rm', '--network', 'none', *flags,
                            proxy['image'], '--config-test'], capture_output=True, text=True)
    return 'pinned OAuth2 Proxy rejected config: ' + check.stderr.strip() if check.returncode else ''


def grafana_github_problem():
    """Native GitHub OAuth permits only the operator team and keeps the local login form."""
    folder = 'infrastructure/observability'
    file = f'{folder}/compose.yml'
    variables = placeholders(folder)
    for required in ('GRAFANA_GITHUB_CLIENT_ID', 'GRAFANA_GITHUB_CLIENT_SECRET'):
        for value in (None, ''):
            missing = {key: current for key, current in variables.items() if key != required}
            if value is not None:
                missing[required] = value
            if compose([file], missing).returncode == 0:
                return f'accepts missing or empty {required}'
    result = compose([file], variables, '--format', 'json')
    if result.returncode:
        return 'unable to render Grafana configuration'
    grafana = json.loads(result.stdout)['services']['grafana']
    env = grafana['environment']
    expected = {
        'GF_AUTH_GITHUB_ENABLED': 'true',
        'GF_AUTH_GITHUB_AUTO_LOGIN': 'false',
        'GF_AUTH_GITHUB_ALLOWED_ORGANIZATIONS': 'chalmers-choir',
        'GF_AUTH_GITHUB_TEAM_IDS': '21242525',
        'GF_AUTH_GITHUB_ROLE_ATTRIBUTE_PATH': "contains(groups || `[]`, '@chalmers-choir/webmasters-active') && 'Editor'",
        'GF_AUTH_GITHUB_ROLE_ATTRIBUTE_STRICT': 'true',
        'GF_AUTH_GITHUB_SKIP_ORG_ROLE_SYNC': 'false',
        'GF_AUTH_GITHUB_ALLOW_ASSIGN_GRAFANA_ADMIN': 'false',
        'GF_AUTH_GENERIC_OAUTH_ENABLED': 'false',
        'GF_AUTH_ANONYMOUS_ENABLED': 'false',
        'GF_AUTH_DISABLE_LOGIN': 'false',
        'GF_AUTH_DISABLE_LOGIN_FORM': 'false',
        'GF_AUTH_LOGIN_COOKIE_NAME': 'grafana_github_session',
        'GF_AUTH_OAUTH_ALLOW_INSECURE_EMAIL_LOOKUP': 'false',
        'GF_AUTH_LOGIN_MAXIMUM_LIFETIME_DURATION': '4h',
    }
    if any(env.get(key) != value for key, value in expected.items()):
        return 'unsafe Grafana GitHub OAuth or local login settings'
    if env.get('GF_SECURITY_ADMIN_USER') != 'csk' or not env.get('GF_SECURITY_ADMIN_PASSWORD'):
        return 'local emergency account missing'
    return ''


def ops_github_login_problem(tier):
    """Ops must retain Hub login when opting into GitHub operator login."""
    variables = placeholders('base/csk-ops')
    github = {
        'GITHUB_CLIENT_ID': 'dummy-github-client',
        'GITHUB_CLIENT_SECRET': 'dummy-github-secret',
    }
    hub = {
        'OIDC_ISSUER': variables['HUB_ISSUER'],
        'OIDC_CLIENT_ID': variables['HUB_CLIENT_ID'],
        'OIDC_CLIENT_SECRET': variables['HUB_CLIENT_SECRET'],
        'COOKIE_SECRET': variables['COOKIE_SECRET'],
    }
    without = {key: value for key, value in variables.items() if key not in github}
    defaults = {'GITHUB_CLIENT_ID': '', 'GITHUB_CLIENT_SECRET': ''}
    files = ['base/csk-ops/compose.yml', f'{tier}/csk-ops/compose.yml']
    for extra, expected in (({}, defaults),
                            ({key: '' for key in github}, defaults),
                            (github, github)):
        result = compose(files, {**without, **extra}, '--format', 'json')
        if result.returncode:
            return 'unable to render Ops Compose files'
        environment = json.loads(result.stdout)['services']['app']['environment']
        if not all(environment.get(key) == value for key, value in {**hub, **expected}.items()):
            return 'GitHub operator or existing Hub sign-in configuration differs'
    return ''


def diagnostics_settings_problem(app, tier, key, receiving_service, value):
    """Optional settings are empty when omitted and pass through only to their server."""
    variables = placeholders(f'base/{app}')
    variables.pop(key)
    files = [f'base/{app}/compose.yml', f'{tier}/{app}/compose.yml']
    for extra, expected in (({}, ''), ({key: ''}, ''), ({key: value}, value)):
        result = compose(files, {**variables, **extra}, '--format', 'json')
        if result.returncode:
            return f'unable to render {app} Compose files'
        services = json.loads(result.stdout)['services']
        if services[receiving_service]['environment'].get(key) != expected:
            return f'{key} was not passed through unchanged'
        if any(key in service.get('environment', {}) for name, service in services.items()
               if name != receiving_service):
            return f'{key} is exposed to an unrelated container'
    return ''


def host_metrics_problem():
    """The optional host metrics layer has no host bind, public ports or sensitive metrics."""
    result = compose(['infrastructure/host-metrics/compose.yml'], {}, '--format', 'json')
    if result.returncode:
        return 'unable to render host metrics stack'
    config = json.loads(result.stdout)
    exporter, prometheus = (config['services'][name] for name in ('node-exporter', 'prometheus'))
    for service in (exporter, prometheus):
        if (not re.search(r'@sha256:[0-9a-f]{64}$', service['image']) or
                service.get('user') != '65534:65534' or not service.get('read_only') or
                service.get('cap_drop') != ['ALL'] or
                'no-new-privileges:true' not in service.get('security_opt', []) or
                any(service.get(key) for key in ('privileged', 'cap_add', 'ports', 'pid', 'network_mode', 'devices')) or
                not service.get('mem_limit') or not service.get('cpus') or
                service.get('labels', {}).get('traefik.enable') != 'false'):
            return 'unsafe host metrics container settings'
        if any(v['type'] != 'volume' for v in service.get('volumes', [])):
            return 'host metrics must not bind-mount host paths'
    volumes = exporter['volumes']
    if (len(volumes) != 1 or volumes[0]['source'] != 'disk_probe' or
            volumes[0]['target'] != '/host/disk' or not volumes[0].get('read_only') or
            not volumes[0].get('volume', {}).get('nocopy')):
        return 'exporter may only stat the empty read-only probe volume'
    if (set(exporter['networks']) != {'scrape'} or set(prometheus['networks']) != {'scrape', 'grafana'} or
            set(config['networks']) != {'scrape', 'grafana'} or
            not all(n.get('internal') for n in config['networks'].values())):
        return 'host metrics networks must remain separate and internal'
    commands = set(exporter['command'])
    if (not {'--collector.disable-defaults', '--collector.cpu', '--collector.meminfo',
             '--collector.filesystem'}.issubset(commands) or
            '--collector.filesystem.mount-points-include=^/host/disk\\z' not in commands or
            any(c.startswith('--collector.') and c not in {
                '--collector.disable-defaults', '--collector.cpu', '--collector.meminfo',
                '--collector.filesystem', '--collector.filesystem.mount-points-include=^/host/disk\\z',
            } for c in commands)):
        return 'exporter must keep only the approved collectors and mountpoint'
    if (not {'--storage.tsdb.retention.time=14d', '--storage.tsdb.retention.size=512MB'}.issubset(prometheus['command']) or
            any(c.startswith('--web.enable-') for c in prometheus['command'])):
        return 'unsafe Prometheus retention or enabled mutation API'
    content = config['configs']['prometheus']['content']
    allowed_metrics = ('node_cpu_seconds_total|node_memory_Mem(Total|Available)_bytes|'
                       'node_filesystem_(size_bytes|avail_bytes|device_error)|node_scrape_collector_success')
    if (f"regex: '{allowed_metrics}'" not in content or
            "regex: '__name__|job|instance|cpu|mode|collector|mountpoint'" not in content):
        return 'host metrics and labels must be allowlisted'
    with tempfile.NamedTemporaryFile('w', suffix='.yml') as fixture:
        fixture.write(content)
        fixture.flush()
        Path(fixture.name).chmod(0o644)
        check = subprocess.run(['docker', 'run', '--rm', '--network', 'none', '--read-only',
                                '--entrypoint', '/bin/promtool', '-v', f'{fixture.name}:/config.yml:ro',
                                prometheus['image'], 'check', 'config', '/config.yml'],
                               capture_output=True, text=True)
    return 'pinned promtool rejected config: ' + check.stderr.strip() if check.returncode else ''


def grafana_host_metrics_problem():
    """Only Grafana can query the aggregate metrics; validate the actual dashboard PromQL."""
    folder = 'infrastructure/observability'
    rendered = compose([f'{folder}/compose.yml'], placeholders(folder), '--format', 'json')
    metrics = compose(['infrastructure/host-metrics/compose.yml'], {}, '--format', 'json')
    if rendered.returncode or metrics.returncode:
        return 'unable to render metrics and observability stacks'
    config, host = (json.loads(result.stdout) for result in (rendered, metrics))
    network = config['networks']['host_metrics']
    if (network.get('external') is not True or network.get('name') != 'csk-host-metrics' or
            host['networks']['grafana'].get('name') != network['name'] or
            'csk-host-prometheus' not in host['services']['prometheus']['networks']['grafana']['aliases']):
        return 'Grafana must join the existing internal metrics network using its private alias'
    attached = {name for name, service in config['services'].items()
                if 'host_metrics' in service.get('networks', {})}
    if attached != {'grafana'}:
        return 'only Grafana may join the host metrics network'
    if set(config['services']['grafana']['networks']) != {'default', 'traefik_proxy', 'host_metrics'}:
        return 'Grafana must preserve its existing log and public proxy networks'
    configs = config['configs']
    datasource = configs['host_metrics_datasource']['content']
    if not all(required in datasource for required in (
            'uid: csk-host-prometheus', 'type: prometheus', 'access: proxy',
            'url: http://csk-host-prometheus:9090', 'isDefault: false', 'editable: false')):
        return 'host metrics must use a non-default server-proxied private datasource'
    dashboard = json.loads(configs['host_metrics_dashboard']['content'])
    panels = dashboard['panels']
    targets = [target for panel in panels for target in panel['targets']]
    if len(panels) != 4 or any(target['datasource'].get('uid') != 'csk-host-prometheus' for target in targets):
        return 'infrastructure dashboard must query the private host metrics datasource'
    # Use Prometheus's own parser, checking the exact dashboard expressions as inert recording rules.
    rules = {'groups': [{'name': 'dashboard', 'rules': [
        {'record': f'test_dashboard_{index}', 'expr': target['expr']}
        for index, target in enumerate(targets)]}]}
    with tempfile.NamedTemporaryFile('w', suffix='.yml') as fixture:
        json.dump(rules, fixture)
        fixture.flush()
        Path(fixture.name).chmod(0o644)
        check = subprocess.run(['docker', 'run', '--rm', '--network', 'none', '--read-only',
                                '--entrypoint', '/bin/promtool', '-v', f'{fixture.name}:/rules.yml:ro',
                                host['services']['prometheus']['image'], 'check', 'rules', '/rules.yml'],
                               capture_output=True, text=True)
    return 'pinned promtool rejected dashboard PromQL: ' + check.stderr.strip() if check.returncode else ''


def checks():
    """What was checked, and the problem or an empty string."""
    for path in sorted((ROOT / 'infrastructure').glob('*/compose.yml')):
        folder = f'infrastructure/{path.parent.name}'
        yield folder, invalid([f'{folder}/compose.yml'], placeholders(folder))
    yield 'Host metrics scope, network isolation and pinned Prometheus configuration', host_metrics_problem()
    yield 'Grafana private host metrics datasource and dashboard PromQL', grafana_host_metrics_problem()
    yield 'Database browser isolates production and non-production', gateway_problem()
    # Once DEV storage is Git-managed, Portainer also validates the overlay alone.
    base, overlay = 'infrastructure/storage/compose.yml', 'dev/storage/compose.yml'
    variables = placeholders('infrastructure/storage')
    yield f'{overlay} on its own', invalid([overlay], variables)
    yield f'{base} + {overlay}', invalid([base, overlay], variables)
    base_result = compose([base], variables, '--format', 'json')
    merged_result = compose([base, overlay], variables, '--format', 'json')
    if base_result.returncode or merged_result.returncode:
        yield 'DEV Garage image matches base', 'unable to render storage Compose files'
    else:
        base_image = json.loads(base_result.stdout)['services']['garage']['image']
        merged_image = json.loads(merged_result.stdout)['services']['garage']['image']
        yield 'DEV Garage image matches base', '' if base_image == merged_image else 'DEV overlay uses a different Garage image'
    for path in sorted((ROOT / 'base').glob('*/compose.yml')):
        folder = f'base/{path.parent.name}'
        file, variables = f'{folder}/compose.yml', placeholders(folder)
        yield f'{folder} on its own', invalid([file], variables)
        if path.parent.name not in WITHOUT_DATA:
            yield f'{folder} requires S3_ENDPOINT', endpoint_problem(file, variables)
            yield f'{folder} migrates with bun run db:migrate', '' if MIGRATE in path.read_text() else "it doesn't"
        for environment in ('production', 'staging'):
            pins = f'{environment}/{path.parent.name}/compose.yml'
            if (ROOT / pins).is_file():
                yield f'{pins} on its own', invalid([pins], variables)
                yield f'{folder} + {pins}', invalid([file, pins], variables)
    for app, tier in [('csk-hub', 'dev'), ('csk-bookie', 'dev'), ('csk-bookie', 'staging')]:
        yield f'{tier}/{app} captures mail in Mailpit', mailpit_problem(app, tier)
    yield 'Hub DEV seed receives validated runtime settings', hub_dev_seed_problem()
    yield 'Hub staging honours configured SMTP settings', hub_staging_smtp_problem()
    yield 'Mailpit requires GitHub webmasters-active without bypass', mailpit_oauth_problem()
    yield 'Grafana requires GitHub operator team and retains local login', grafana_github_problem()
    for tier in ('production', 'staging'):
        yield f'{tier}/csk-ops supports optional GitHub login', ops_github_login_problem(tier)
        targets = ('development', 'staging') if tier == 'staging' else ('production',)
        credentials = json.dumps({target: {'clientId': 'dummy-' + target, 'clientSecret': 'fake-' + target}
                                  for target in targets}, separators=(',', ':'))
        yield f'{tier}/csk-ops optional diagnostics credentials', diagnostics_settings_problem(
            'csk-ops', tier, 'DIAGNOSTICS_CLIENTS', 'app', credentials)
    # An app that isn't split into base/: its production file is the whole stack.
    for path in sorted((ROOT / 'production').glob('*/compose.yml')):
        folder = f'production/{path.parent.name}'
        if not (ROOT / 'base' / path.parent.name).is_dir():
            yield folder, invalid([f'{folder}/compose.yml'], placeholders(folder))


def main():
    failed = False
    for label, problem in checks():
        print(f'✖ {label}: {problem}' if problem else f'✓ {label}', flush=True)
        failed = failed or bool(problem)
    sys.exit(failed)


if __name__ == '__main__':
    main()
