"""Store a distinct Bookie service pair in restored settings, with a matching DEV seed."""
import argparse
import json
import re
import runpy
import secrets
import sys
from pathlib import Path

csk = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))
ID, SECRET = 'API_CLIENT_ID', 'API_CLIENT_SECRET'
SEED = 'DEMO_BOOKIE_SERVICE_CLIENT'


def read(path):
    csk['check'](not path.parent.is_symlink(), 'Refusing linked settings directory')
    return csk['env_file'](path)


def valid(pair):
    return (isinstance(pair, dict) and pair.keys() == {'clientId', 'clientSecret'}
            and all(isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_-]+', v) for v in pair.values())
            and pair['clientId'] != pair['clientSecret'])


def bookie_settings(file, tier):
    suffix = '' if tier == 'production' else '-' + tier
    prefix = '' if tier == 'production' else tier + '-'
    csk['check'](file.name == f'csk-bookie{suffix}.env', 'Unexpected Bookie settings file')
    env = read(file)
    csk['check'](env.get('PUBLIC_HOST') == f'{prefix}bookie.chalmerssangkor.se'
                 and env.get('BOOKIE_HUB_ISSUER') == f'https://{prefix}portal.chalmerssangkor.se/api/auth'
                 and env.get('CHOIR_WEBSITE_URL') == ('https://chalmerssangkor.se' if not prefix else f'https://{tier}.chalmerssangkor.se'),
                 'Unexpected Bookie host, Hub issuer or website origin')
    fields = [env.get(ID, ''), env.get(SECRET, '')]
    csk['check'](bool(fields[0]) == bool(fields[1]), 'Incomplete service credentials; restore both')
    pair = dict(zip(('clientId', 'clientSecret'), fields)) if all(fields) else None
    csk['check'](pair is None or valid(pair), 'Invalid service credentials')
    return env, pair


def check_pair(pair, env):
    csk['check'](valid(pair), 'Supply two distinct URL-safe service credentials')
    csk['check'](not set(pair.values()) & {v for k, v in env.items() if k not in (ID, SECRET)},
                 'Service credentials must differ from existing login, cookie and other credentials')


def write(file, env, changes):
    if all(env.get(key) == value for key, value in changes.items()):
        file.chmod(0o600)
        return False
    previous = file.read_text(encoding='utf8')
    lines = [line for line in previous.splitlines() if line.partition('=')[0] not in changes]
    lines.extend(f'{key}={value}' for key, value in changes.items())
    csk['write_file'](file, ('\n'.join(lines) + '\n').encode())
    return True


def update(file, tier, pair, replace=False):
    env, current = bookie_settings(file, tier)
    csk['check'](tier != 'dev', 'Use sync-dev for DEV')
    csk['check'](not current or replace, 'Confirm replacement first')
    check_pair(pair, env)
    return write(file, env, {ID: pair['clientId'], SECRET: pair['clientSecret']})


def sync_dev(file, hub_file):
    env, current = bookie_settings(file, 'dev')
    csk['check'](hub_file.name == 'csk-hub-dev.env' and file.parent == hub_file.parent,
                 'Expected both restored DEV settings files in the same directory')
    hub = read(hub_file)
    csk['check'](hub.get('PUBLIC_HOST') == 'dev-portal.chalmerssangkor.se', 'Unexpected DEV Hub host')
    try:
        seed = csk['decode'](hub[SEED]) if hub.get(SEED) else None
        other = csk['decode'](hub['DEMO_OPS_SERVICE_CLIENT']) if hub.get('DEMO_OPS_SERVICE_CLIENT') else None
    except (ValueError, SystemExit):
        raise SystemExit('Invalid DEV service seed JSON') from None
    csk['check'](not hub.get(SEED) or valid(seed), 'Invalid Bookie service seed pair')
    csk['check'](not hub.get('DEMO_OPS_SERVICE_CLIENT') or valid(other), 'Invalid Ops service seed pair')
    csk['check'](not seed or not current or seed == current, 'DEV Bookie credentials differ; restore a matching pair')
    pair = seed or current or {'clientId': secrets.token_urlsafe(32), 'clientSecret': secrets.token_urlsafe(32)}
    check_pair(pair, env)
    login_values = {value for entry in hub.get('DEMO_SIGN_IN_CLIENTS', '').split() for value in entry.split(',')[2:]}
    hub_values = {value for key, value in hub.items() if key != SEED}
    csk['check'](not set(pair.values()) & (login_values | hub_values | set((other or {}).values())),
                 'Use separate Bookie, Hub login and Ops service credentials')
    # Both input files validated before writing. Each write is atomic; a rerun adopts the pair from either.
    changed_hub = write(hub_file, hub, {SEED: json.dumps(pair, separators=(',', ':'))})
    changed_bookie = write(file, env, {ID: pair['clientId'], SECRET: pair['clientSecret']})
    return changed_hub or changed_bookie


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'update', 'sync-dev'])
    parser.add_argument('file', type=Path)
    parser.add_argument('tier', choices=['dev', 'staging', 'production'])
    parser.add_argument('--hub-file', type=Path)
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args()
    if args.action == 'sync-dev':
        if args.tier != 'dev' or not args.hub_file or args.replace:
            parser.error('sync-dev requires dev and --hub-file, without --replace')
        print('saved' if sync_dev(args.file, args.hub_file) else 'unchanged')
    elif args.action == 'check':
        _, pair = bookie_settings(args.file, args.tier)
        print('configured' if pair else 'empty')
    else:
        fields = sys.stdin.read().splitlines()
        csk['check'](len(fields) == 2, 'Both client ID and secret required')
        update(args.file, args.tier, dict(zip(('clientId', 'clientSecret'), fields)), args.replace)


if __name__ == '__main__':
    main()
