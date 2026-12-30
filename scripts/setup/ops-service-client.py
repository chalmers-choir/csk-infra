"""Inspect or update one target in the operator's restored Ops settings file."""
import argparse
import json
import re
import runpy
import secrets
import sys
from pathlib import Path

csk = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))


def valid(value):
    return isinstance(value, str) and bool(value) and not any(char.isspace() or ord(char) < 32 for char in value)


def valid_pair(pair):
    return isinstance(pair, dict) and pair.keys() == {'clientId', 'clientSecret'} and all(map(valid, pair.values()))


def restored(file):
    if file.parent.is_symlink():
        raise SystemExit('Refusing linked settings directory')
    return csk['env_file'](file)


def settings(file, target):
    allowed = {'development', 'staging'} if file.name == 'csk-ops-staging.env' else {'production', 'development', 'staging'}
    if (file.name == 'csk-ops.env' and target != 'production' or
            file.name == 'csk-ops-staging.env' and target not in {'development', 'staging'} or
            file.name not in ('csk-ops.env', 'csk-ops-staging.env')):
        raise SystemExit('Invalid Ops target or settings file')
    env = restored(file)
    try:
        clients = csk['decode'](env.get('DIAGNOSTICS_CLIENTS') or '{}')
    except (ValueError, SystemExit):
        raise SystemExit('Invalid DIAGNOSTICS_CLIENTS JSON') from None
    if not isinstance(clients, dict) or not clients.keys() <= allowed:
        raise SystemExit('Invalid DIAGNOSTICS_CLIENTS targets')
    if not all(map(valid_pair, clients.values())):
        raise SystemExit('Invalid DIAGNOSTICS_CLIENTS credential pair')
    return env, clients


def check_pair(env, clients, target, pair):
    if not valid_pair(pair):
        raise SystemExit('Both client ID and secret are required, without whitespace')
    login = {env.get(key) for key in ('OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'GITHUB_CLIENT_ID',
                                     'GITHUB_CLIENT_SECRET', 'COOKIE_SECRET')}
    if set(pair.values()) & login:
        raise SystemExit('Use separate service credentials, not login or cookie credentials')
    if any(other != target and set(entry.values()) & set(pair.values()) for other, entry in clients.items()):
        raise SystemExit('Use separate service credentials for each target')


def write_setting(file, env, key, data):
    if env.get(key) and csk['decode'](env[key]) == data:
        file.chmod(0o600)
        return False
    value = key + '=' + json.dumps(data, separators=(',', ':'))
    text = file.read_text(encoding='utf8')
    lines = text.splitlines(keepends=True)
    if key in env:
        lines = [value + ('\n' if line.endswith('\n') else '') if line.startswith(key + '=') else line for line in lines]
    else:
        lines += ['\n' if text and not text.endswith('\n') else '', value + '\n']
    # csk's atomic writer creates a private 0600 file in the same directory.
    csk['write_file'](file, ''.join(lines).encode())
    return True


def update(file, target, client_id, client_secret, replace=False):
    env, clients = settings(file, target)
    if target in clients and not replace:
        raise SystemExit('Target already configured; confirm replacement first')
    pair = {'clientId': client_id, 'clientSecret': client_secret}
    check_pair(env, clients, target, pair)
    clients[target] = pair
    write_setting(file, env, 'DIAGNOSTICS_CLIENTS', clients)


def sync_dev(ops_file, hub_file):
    """Keep the DEV seed pair identical to staging Ops' development credentials."""
    if ops_file.name != 'csk-ops-staging.env' or hub_file.name != 'csk-hub-dev.env' or ops_file.parent != hub_file.parent:
        raise SystemExit('Expected restored staging Ops and DEV Hub settings in the same directory')
    env, clients = settings(ops_file, 'development')
    hub = restored(hub_file)
    if (env.get('PUBLIC_HOST'), hub.get('PUBLIC_HOST')) != (
            'staging-ops.chalmerssangkor.se', 'dev-portal.chalmerssangkor.se'):
        raise SystemExit('Expected staging Ops and DEV Hub public hosts')
    try:
        seed = csk['decode'](hub['DEMO_OPS_SERVICE_CLIENT']) if hub.get('DEMO_OPS_SERVICE_CLIENT') else None
    except (ValueError, SystemExit):
        raise SystemExit('Invalid DEMO_OPS_SERVICE_CLIENT JSON') from None
    if hub.get('DEMO_OPS_SERVICE_CLIENT') and not valid_pair(seed):
        raise SystemExit('Invalid DEMO_OPS_SERVICE_CLIENT credential pair')
    current = clients.get('development')
    if seed is not None and current is not None and seed != current:
        raise SystemExit('DEV Ops credentials differ. Restore a matching pair before retrying; nothing was changed.')
    pair = seed or current or {'clientId': secrets.token_urlsafe(32), 'clientSecret': secrets.token_urlsafe(32)}
    check_pair(env, clients, 'development', pair)
    if len(set(pair.values())) != 2 or not all(re.fullmatch(r'[A-Za-z0-9_-]+', value) for value in pair.values()):
        raise SystemExit('Expected separate URL-safe DEV service credentials')
    # Never copy a Hub login credential or another Hub setting into the machine pair.
    login_clients = [value for entry in hub.get('DEMO_SIGN_IN_CLIENTS', '').split() for value in entry.split(',')[2:]]
    hub_values = [value for key, value in hub.items() if key != 'DEMO_OPS_SERVICE_CLIENT']
    try:
        bookie = csk['decode'](hub['DEMO_BOOKIE_SERVICE_CLIENT']) if hub.get('DEMO_BOOKIE_SERVICE_CLIENT') else None
    except (ValueError, SystemExit):
        raise SystemExit('Invalid DEMO_BOOKIE_SERVICE_CLIENT JSON') from None
    if hub.get('DEMO_BOOKIE_SERVICE_CLIENT') and not valid_pair(bookie):
        raise SystemExit('Invalid DEMO_BOOKIE_SERVICE_CLIENT credential pair')
    if any(value in login_clients or value in hub_values or value in (bookie or {}).values() for value in pair.values()):
        raise SystemExit('Use separate DEV service credentials, not a Hub login or other secret')
    clients['development'] = pair
    # Validate both complete input files before modifying either. If interrupted between atomic
    # writes, a rerun reuses the saved pair instead of rotating it.
    changed_hub = write_setting(hub_file, hub, 'DEMO_OPS_SERVICE_CLIENT', pair)
    changed_ops = write_setting(ops_file, env, 'DIAGNOSTICS_CLIENTS', clients)
    return changed_hub or changed_ops


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'update', 'sync-dev'])
    parser.add_argument('file', type=Path)
    parser.add_argument('target', choices=['development', 'staging', 'production'])
    parser.add_argument('--replace', action='store_true')
    parser.add_argument('--hub-file', type=Path)
    args = parser.parse_args()
    if args.action == 'sync-dev':
        if args.target != 'development' or not args.hub_file or args.replace:
            parser.error('sync-dev requires development and --hub-file, without --replace')
        print('saved' if sync_dev(args.file, args.hub_file) else 'unchanged')
    elif args.action == 'check':
        _, clients = settings(args.file, args.target)
        print('configured' if args.target in clients else 'empty')
    else:
        pair = sys.stdin.read().splitlines()
        if len(pair) != 2:
            raise SystemExit('Both client ID and secret are required')
        update(args.file, args.target, *pair, replace=args.replace)


if __name__ == '__main__':
    main()
