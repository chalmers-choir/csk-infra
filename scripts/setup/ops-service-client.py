"""Inspect or update one target in the operator's restored Ops settings file."""
import argparse
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

csk = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))


def valid(value):
    return isinstance(value, str) and bool(value) and not any(char.isspace() or ord(char) < 32 for char in value)


def settings(file, target):
    allowed = {'development', 'staging'} if file.name == 'csk-ops-staging.env' else {'production', 'development', 'staging'}
    if (file.name == 'csk-ops.env' and target != 'production' or
            file.name == 'csk-ops-staging.env' and target not in {'development', 'staging'} or
            file.name not in ('csk-ops.env', 'csk-ops-staging.env')):
        raise SystemExit('Invalid Ops target or settings file')
    env = csk['env_file'](file)
    try:
        clients = csk['decode'](env.get('DIAGNOSTICS_CLIENTS') or '{}')
    except (ValueError, SystemExit):
        raise SystemExit('Invalid DIAGNOSTICS_CLIENTS JSON') from None
    if not isinstance(clients, dict) or not clients.keys() <= allowed:
        raise SystemExit('Invalid DIAGNOSTICS_CLIENTS targets')
    for entry in clients.values():
        if not isinstance(entry, dict) or entry.keys() != {'clientId', 'clientSecret'} or not all(map(valid, entry.values())):
            raise SystemExit('Invalid DIAGNOSTICS_CLIENTS credential pair')
    return env, clients


def update(file, target, client_id, client_secret, replace=False):
    env, clients = settings(file, target)
    if target in clients and not replace:
        raise SystemExit('Target already configured; confirm replacement first')
    if not valid(client_id) or not valid(client_secret):
        raise SystemExit('Both client ID and secret are required, without whitespace')
    if client_id in (env.get('HUB_CLIENT_ID'), env.get('GITHUB_CLIENT_ID')) or client_secret in (
            env.get('HUB_CLIENT_SECRET'), env.get('GITHUB_CLIENT_SECRET'), env.get('COOKIE_SECRET')):
        raise SystemExit('Use separate service credentials, not login or cookie credentials')
    if any(other != target and (entry['clientId'] == client_id or entry['clientSecret'] == client_secret)
           for other, entry in clients.items()):
        raise SystemExit('Use separate service credentials for each target')
    clients[target] = {'clientId': client_id, 'clientSecret': client_secret}
    value = 'DIAGNOSTICS_CLIENTS=' + json.dumps(clients, separators=(',', ':'))
    text = file.read_text(encoding='utf8')
    lines = text.splitlines(keepends=True)
    if 'DIAGNOSTICS_CLIENTS' in env:
        lines = [value + ('\n' if line.endswith('\n') else '') if line.startswith('DIAGNOSTICS_CLIENTS=') else line for line in lines]
    else:
        lines += ['\n' if text and not text.endswith('\n') else '', value + '\n']
    # Write atomically in the same directory with mode 0600; don't expose values in command arguments.
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', dir=file.parent, encoding='utf8', delete=False) as handle:
            temp = Path(handle.name)
            handle.writelines(lines)
        os.replace(temp, file)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'update'])
    parser.add_argument('file', type=Path)
    parser.add_argument('target', choices=['development', 'staging', 'production'])
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args()
    if args.action == 'check':
        _, clients = settings(args.file, args.target)
        print('configured' if args.target in clients else 'empty')
    else:
        pair = sys.stdin.read().splitlines()
        if len(pair) != 2:
            raise SystemExit('Both client ID and secret are required')
        update(args.file, args.target, *pair, replace=args.replace)


if __name__ == '__main__':
    main()
