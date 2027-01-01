"""Keep the additional first-party service clients separate from Login, Bookie and Ops clients."""
import argparse
import json
import runpy
import secrets
import sys
from pathlib import Path

csk = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))
bookie = runpy.run_path(str(Path(__file__).with_name('bookie-service-client.py')))
check = csk['check']
ID, SECRET = 'API_CLIENT_ID', 'API_CLIENT_SECRET'
SEED = 'DEMO_SERVICE_CLIENTS'
APPS = {
    'csk-hub': 'portal', 'klokkylen': 'klokkylen', 'utantill': 'utantill', 'chalmers-sangkor': '',
}
HOSTS = {**APPS, 'csk-bookie': 'bookie', 'csk-ops': 'ops'}


def host(app, tier):
    prefix = '' if tier == 'production' else tier
    subdomain = '-'.join(filter(None, (prefix, HOSTS[app])))
    return f'{subdomain}.chalmerssangkor.se' if subdomain else 'chalmerssangkor.se'


def pair_from(env, app):
    fields = [env.get(ID, ''), env.get(SECRET, '')]
    check(bool(fields[0]) == bool(fields[1]), f'Incomplete service credentials for {app}; restore both')
    pair = dict(zip(('clientId', 'clientSecret'), fields)) if fields[0] else None
    check(pair is None or bookie['valid'](pair), f'Invalid service credentials for {app}')
    return pair


def decode_seed(value):
    if not value:
        return {}
    try:
        pairs = csk['decode'](value)
    except (ValueError, SystemExit):
        raise SystemExit(f'Invalid {SEED} JSON') from None
    check(isinstance(pairs, dict) and pairs.keys() <= APPS.keys()
          and all(bookie['valid'](pair) for pair in pairs.values()), f'Invalid {SEED} credentials')
    return pairs


def validate(settings, pairs):
    """Only the new pairs must differ; don't rotate or modify any existing other client."""
    reserved = set()
    for app, env in settings.items():
        reserved.update(value for key, value in env.items()
                        if key not in (ID, SECRET, SEED) and value)
        if app not in APPS:
            reserved.update(env.get(key, '') for key in (ID, SECRET))
    hub = settings['csk-hub']
    for entry in hub.get('DEMO_SIGN_IN_CLIENTS', '').split():
        reserved.update(entry.split(',')[2:])
    for name in ('DEMO_OPS_SERVICE_CLIENT', 'DEMO_BOOKIE_SERVICE_CLIENT', 'DIAGNOSTICS_CLIENTS'):
        # Extract nested credentials from the existing JSON without including their values in errors.
        raw = (settings.get('csk-ops', {}) if name == 'DIAGNOSTICS_CLIENTS' else hub).get(name)
        if raw:
            try:
                data = csk['decode'](raw)
            except (ValueError, SystemExit):
                raise SystemExit(f'Invalid {name} JSON') from None
            entries = data.values() if name == 'DIAGNOSTICS_CLIENTS' and isinstance(data, dict) else [data]
            for entry in entries:
                check(isinstance(entry, dict), f'Invalid {name} credentials')
                reserved.update(value for key, value in entry.items()
                                if key in ('clientId', 'clientSecret') and isinstance(value, str))
    for app, pair in pairs.items():
        check(bookie['valid'](pair), f'Invalid service credentials for {app}')
        check(not set(pair.values()) & reserved, f'Use distinct service credentials for {app}')
        reserved.update(pair.values())


def dev_pairs(settings, *, prepare=False):
    """Derive seed credentials from restored files. Only the wizard can recover/generate a missing pair."""
    seed = decode_seed(settings['csk-hub'].get(SEED))
    pairs = {}
    for app in APPS:
        current = pair_from(settings[app], app)
        saved = seed.get(app)
        check(not saved or saved == current or (prepare and not current),
              f'DEV {app} credentials differ; restore matching credentials')
        pair = current or saved
        if prepare and not pair:
            pair = {'clientId': secrets.token_urlsafe(32), 'clientSecret': secrets.token_urlsafe(32)}
        if pair:
            pairs[app] = pair
    check(not pairs or pairs.keys() == APPS.keys(),
          'Incomplete DEV service client portfolio; run wizard-service-clients.sh --dev')
    validate(settings, pairs)
    return pairs


def read_settings(directory, tier):
    check(not directory.is_symlink(), 'Refusing linked settings directory')
    suffix = '' if tier == 'production' else '-' + tier
    files = {app: directory / f'{app}{suffix}.env' for app in HOSTS if app != 'csk-ops' or tier != 'dev'}
    settings = {app: csk['env_file'](path) for app, path in files.items()}
    for app, values in settings.items():
        check(values.get('PUBLIC_HOST') == host(app, tier), f'Unexpected {app} host for {tier}')
    return files, settings


def sync_dev(directory):
    files, settings = read_settings(directory, 'dev')
    pairs = dev_pairs(settings, prepare=True)  # prevalidate every file before editing any
    changed = False
    for app, pair in pairs.items():
        changes = {ID: pair['clientId'], SECRET: pair['clientSecret']}
        if app == 'csk-hub':
            changes[SEED] = json.dumps(pairs, separators=(',', ':'))
        changed = bookie['write'](files[app], settings[app], changes) or changed
    return changed


def update(directory, tier, app, pair):
    check(tier != 'dev', 'Use sync-dev for DEV')
    files, settings = read_settings(directory, tier)
    pairs = {name: value for name in APPS if (value := pair_from(settings[name], name))}
    check(app not in pairs or pairs[app] == pair, 'Existing service credentials are kept; do not rotate here')
    pairs[app] = pair
    validate(settings, pairs)
    return bookie['write'](files[app], settings[app], {ID: pair['clientId'], SECRET: pair['clientSecret']})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['sync-dev', 'check', 'update'])
    parser.add_argument('directory', type=Path)
    parser.add_argument('tier', choices=['dev', 'staging', 'production'])
    parser.add_argument('app', nargs='?', choices=APPS)
    args = parser.parse_args()
    if args.action == 'sync-dev':
        check(args.tier == 'dev' and not args.app, 'sync-dev prepares all four DEV clients')
        print('saved' if sync_dev(args.directory) else 'unchanged')
    else:
        check(args.tier != 'dev' and args.app, 'Choose the app in staging or production')
        if args.action == 'check':
            _, settings = read_settings(args.directory, args.tier)
            validate(settings, {name: pair for name in APPS if (pair := pair_from(settings[name], name))})
            print('configured' if pair_from(settings[args.app], args.app) else 'empty')
        else:
            fields = sys.stdin.read().splitlines()
            check(len(fields) == 2, 'Both client ID and secret required')
            update(args.directory, args.tier, args.app, dict(zip(('clientId', 'clientSecret'), fields)))


if __name__ == '__main__':
    main()
