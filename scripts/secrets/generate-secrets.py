#!/usr/bin/env python3
"""Write .secrets/<stack>.env for every stack, ready for scripts/csk secrets encrypt.

Without an option it writes production's files. --staging and --dev write <stack>-staging.env and
<stack>-dev.env (docs/staging.md, docs/dev.md).

Each file follows its stack's stack.env.example. A value already in the file is kept, so running it
again changes nothing and never replaces a password that's in use. Empty values are filled in:
  - Random secrets (database passwords, auth secrets, storage keys, Hub's VAPID pair) are generated.
  - PostgreSQL's DATABASES and storage's STORAGE_BUCKETS are always rebuilt from the apps' files, so
    that passwords and keys match on both sides. In dev, so are the sign-in clients in Hub's demo data.
  - Grafana's email account is copied from Hub's.
  - What comes from elsewhere (Hub clients, Mollie, SMTP) is left empty and listed.
Variables that are no longer in the example are dropped. The previous file is kept as a .bak.

Staging and dev get their own secrets, hosts and names. Their TRUSTED_PROXIES equals production's,
since the Traefik network is the same, so run this for production first.

Needs openssl. Never commit .secrets/, which Git ignores.
"""
import argparse
import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / '.secrets'
DOMAIN = 'chalmerssangkor.se'

# Each app's folder in base/, and its database. CSK Ops has none.
APPS = {
    'csk-hub': 'csk_hub',
    'csk-bookie': 'csk_bookie',
    'klokkylen': 'csk_klokkylen',
    'utantill': 'csk_utantill',
    'chalmers-sangkor': 'csk_sangkor',
}
HEX = {'POSTGRES_PASSWORD', 'POSTGRES_APP_PASSWORD', 'POSTGRES_ADMIN_PASSWORD', 'BETTER_AUTH_SECRET',
       'MESSAGE_ENCRYPTION_KEYS',
       'GARAGE_RPC_SECRET', 'S3_SECRET_ACCESS_KEY', 'GRAFANA_ADMIN_PASSWORD', 'GRAFANA_SECRET_KEY',
       'COOKIE_SECRET', 'BROWSER_PASSWORD', 'GATEWAY_PASSWORD'}
# 32 characters, because oauth2-proxy uses the text itself as a 32-byte key.
HEX16 = {'MAILPIT_COOKIE_SECRET', 'GATEWAY_COOKIE_SECRET'}
BASE64 = {'GARAGE_ADMIN_TOKEN', 'KLOKKYLEN_COOKIE_SECRET', 'KLOKKYLEN_HUB_TOKEN_KEY'}


# Runtime COOKIE_SECRET maps to these per-stack settings; keep existing Klokkylen key intact.
COOKIE_KEYS = {
    'csk-bookie': ('COOKIE_SECRET', 'BOOKIE_HUB_CLIENT_SECRET'),
    'klokkylen': ('KLOKKYLEN_COOKIE_SECRET', 'KLOKKYLEN_HUB_CLIENT_SECRET'),
    'utantill': ('COOKIE_SECRET', 'UTANTILL_HUB_CLIENT_SECRET'),
    'chalmers-sangkor': ('COOKIE_SECRET', 'OIDC_CLIENT_SECRET'),
    'csk-ops': ('COOKIE_SECRET', 'HUB_CLIENT_SECRET'),
}


def check_cookie(name, app, values, seen):
    if app not in COOKIE_KEYS:
        return
    cookie_field, oidc_field = COOKIE_KEYS[app]
    cookie = values.get(cookie_field, '')
    if (len(cookie) < 32 or cookie in seen or cookie == values.get(oidc_field) or
            cookie == values.get('KLOKKYLEN_HUB_TOKEN_KEY')):
        sys.exit('Check separate, unique cookie secret for ' + app + ' in ' + name)
    seen.add(cookie)


def read_env(path):
    # Keep values exactly as written, quotes included.
    if not path.is_file():
        return {}
    return dict(re.findall(r'^([A-Z][A-Za-z0-9_]*)=(.*)$', path.read_text(encoding='utf8'), re.MULTILINE))


def vapid_pair():
    """A web-push key pair: the uncompressed P-256 public key and the raw private key."""
    def openssl(*args, data=None):
        return subprocess.run(['openssl', *args], input=data, capture_output=True, check=True).stdout

    pem = openssl('ecparam', '-name', 'prime256v1', '-genkey', '-noout')
    public = openssl('ec', '-pubout', '-outform', 'DER', data=pem)[-65:]
    private = openssl('ec', '-outform', 'DER', data=pem)[7:39]
    return [base64.urlsafe_b64encode(key).decode().rstrip('=') for key in (public, private)]


class Environment:
    def __init__(self, name):
        self.name = name
        self.suffix = '' if name == 'production' else '-' + name
        # Later also DATABASES and STORAGE_BUCKETS, once the apps' files are written.
        self.derived = {'DEMO_SIGN_IN_CLIENTS': self.sign_in_clients() if name == 'dev' else ''}
        hub = self.read('csk-hub')
        bookie = self.read('csk-bookie')
        service = [bookie.get('API_CLIENT_ID', ''), bookie.get('API_CLIENT_SECRET', '')]
        if any(service) and (not all(service) or len(set(service)) != 2 or
                             any(not re.fullmatch(r'[A-Za-z0-9_-]+', value) for value in service) or
                             set(service) & {value for key, value in bookie.items()
                                             if key not in ('API_CLIENT_ID', 'API_CLIENT_SECRET')}):
            sys.exit('Invalid Bookie service pair; restore separate credentials or run the service-client wizard.')
        if self.name == 'dev':
            # The wizard creates the pair, not the generator. Derive a seed from the existing
            # Bookie machine pair and refuse mismatched restored settings rather than rotating it.
            expected = dict(zip(('clientId', 'clientSecret'), service)) if all(service) else None
            try:
                seed = json.loads(hub['DEMO_BOOKIE_SERVICE_CLIENT']) if hub.get('DEMO_BOOKIE_SERVICE_CLIENT') else None
            except ValueError:
                sys.exit('Invalid DEMO_BOOKIE_SERVICE_CLIENT JSON; run the DEV service-client wizard.')
            if hub.get('DEMO_BOOKIE_SERVICE_CLIENT') and (not seed or seed != expected):
                sys.exit('DEV Bookie credentials differ; restore both files and run the service-client wizard.')
            if expected:
                self.derived['DEMO_BOOKIE_SERVICE_CLIENT'] = json.dumps(expected, separators=(',', ':'))
        halves = [hub.get('VAPID_PUBLIC_KEY'), hub.get('VAPID_PRIVATE_KEY')]
        if any(halves) and not all(halves):
            sys.exit(f"✖ {self.path('csk-hub')} has only half of the VAPID key pair. "
                     'Restore the other half, or remove both to generate a new pair.')
        # Never replaced, since a new pair stops every existing push subscription.
        self.vapid = vapid_pair() if not any(halves) else ['', '']

    def path(self, stack):
        return OUT / f'{stack}{self.suffix}.env'

    def read(self, stack):
        return read_env(self.path(stack))

    def sign_in_clients(self):
        """Every other app's Hub client, as <app>,<origin>,<client ID>,<client secret>."""
        clients = []
        # Explicit browser-login fields: machine clients must never be seeded as login clients.
        for app in APPS:
            if app not in COOKIE_KEYS:
                continue
            values = self.read(app)
            secret_key = COOKIE_KEYS[app][1]
            client = [values.get(secret_key.removesuffix('SECRET') + 'ID'), values.get(secret_key)]
            if all(client):
                clients.append(','.join([app, 'https://' + values['PUBLIC_HOST'], *client]))
        return ' '.join(clients)

    def preview_default(self, stack, key):
        """What staging and dev use instead of the example's production value."""
        if not self.suffix:
            return ''
        env = self.name
        hosts = {'csk-hub': f'{env}-portal', 'csk-bookie': f'{env}-bookie', 'klokkylen': f'{env}-klokkylen',
                 'utantill': f'{env}-utantill', 'chalmers-sangkor': env, 'csk-ops': f'{env}-ops'}
        if key == 'PUBLIC_HOST' and stack in hosts:
            return f'{hosts[stack]}.{DOMAIN}'
        if key == 'HUB_ISSUER' or key.endswith('_HUB_ISSUER'):
            return f"https://{hosts['csk-hub']}.{DOMAIN}/api/auth"
        return {
            'DATABASE_NETWORK': f'csk-{env}-database',
            'TRAEFIK_ROUTER': stack + self.suffix,
            'S3_ENDPOINT': f'https://{env}-s3.{DOMAIN}',
        }.get(key) or {
            ('drizzle-gateway', 'GATEWAY_HOST'): f'{env}-db.{DOMAIN}',
            ('storage', 'S3_HOST'): f'{env}-s3.{DOMAIN}',
            ('postgres', 'POSTGRES_VOLUME'): f'csk-{env}-postgres-data',
            ('chalmers-sangkor', 'BOOKIE_URL'): f"https://{hosts['csk-bookie']}.{DOMAIN}",
            ('csk-bookie', 'CHOIR_WEBSITE_URL'): f'https://{env}.{DOMAIN}',
        }.get((stack, key), '')

    def fill(self, stack, key):
        """A generated secret, or nothing."""
        # Utantill's bucket key was generated before its stack had one: adopt it, don't replace it.
        if stack == 'utantill' and key in ('S3_ACCESS_KEY_ID', 'S3_SECRET_ACCESS_KEY'):
            for entry in self.read('storage').get('STORAGE_BUCKETS', '').split():
                if entry.startswith('utantill,'):
                    return entry.split(',')[1 if key == 'S3_ACCESS_KEY_ID' else 2]
        # Grafana sends its alerts from Hub's email account.
        if stack == 'observability' and key.startswith('SMTP_'):
            return self.read('csk-hub').get(key, '')
        if key == 'DEMO_PASSWORD' and self.name == 'dev':
            return secrets.token_hex(8)
        if key in HEX:
            return secrets.token_hex(32)
        if key in HEX16:
            return secrets.token_hex(16)
        if key in BASE64:
            return base64.b64encode(secrets.token_bytes(32)).decode()
        return {'S3_ACCESS_KEY_ID': 'GK' + secrets.token_hex(12),
                'VAPID_PUBLIC_KEY': self.vapid[0], 'VAPID_PRIVATE_KEY': self.vapid[1]}.get(key, '')

    def render(self, stack, folder):
        example = ROOT / folder / stack / 'stack.env.example'
        if not example.is_file():
            sys.exit(f'✖ {example} is missing')
        path, old = self.path(stack), self.read(stack)
        values, notes = {}, {'generated': [], 'rebuilt from the app files': []}
        for key, default in read_env(example).items():
            # Service seed pairs are written only by the two-file DEV wizards.
            if key in ('DEMO_OPS_SERVICE_CLIENT', 'DEMO_BOOKIE_SERVICE_CLIENT') and self.name != 'dev':
                continue
            current = old.get(key, '')
            if self.name == 'dev' and (stack, key, current) == ('storage', 'S3_HOST', 'csk-dev-garage'):
                current = ''  # the original dev storage used its internal name here
            if self.name == 'dev' and (key, current) == ('S3_ENDPOINT', 'http://csk-dev-garage:3900'):
                current = ''  # the former default for dev. Other addresses are kept.
            if key in self.derived:
                values[key] = self.derived[key]
                if current and current != values[key]:
                    notes['rebuilt from the app files'].append(key)
            elif key == 'TRUSTED_PROXIES':
                values[key] = current or (read_env(OUT / f'{stack}.env').get(key, '') if self.suffix else '')
            else:
                values[key] = current or self.preview_default(stack, key) or default
                if not values[key]:
                    values[key] = self.fill(stack, key)
                    if values[key]:
                        notes['generated'].append(key)
        notes['dropped (no longer in the example)'] = [key for key in old if key not in values]
        self.write(path, ''.join(f'{key}={value}\n' for key, value in values.items()), notes)
        empty = [key for key, value in values.items()
                 if not value and key not in ('DEMO_OPS_SERVICE_CLIENT', 'DEMO_BOOKIE_SERVICE_CLIENT')
                 and (self.name == 'dev' or not key.startswith('DEMO_'))]
        if empty:
            print('      still empty:', *empty)

    def write(self, path, text, notes):
        if path.is_file():
            if path.read_text(encoding='utf8') == text:
                print(f'  {path.stem}: unchanged')
                return
            shutil.copy2(path, f"{path}.{time.strftime('%Y%m%d%H%M%S')}.bak")
        with tempfile.NamedTemporaryFile('w', dir=OUT, delete=False, encoding='utf8') as temp:
            temp.write(text)
        os.replace(temp.name, path)
        print(f'  {path.stem}: written')
        for note, keys in notes.items():
            if keys:
                print(f'      {note}:', *keys)


def check_storage(name, app, values, seen):
    host = ('' if name == 'production' else name + '-') + 's3.' + DOMAIN
    if app == 'storage':
        if values.get('S3_HOST') != host:
            sys.exit('Unexpected Garage host for ' + name)
        return
    key, secret = values.get('S3_ACCESS_KEY_ID', ''), values.get('S3_SECRET_ACCESS_KEY', '')
    if (values.get('S3_ENDPOINT') != 'https://' + host or
            not re.fullmatch(r'GK[0-9a-f]{24}', key) or not re.fullmatch(r'[0-9a-f]{64}', secret)
            or key in seen or secret in seen):
        sys.exit('Check storage endpoint and unique credentials for ' + app + ' in ' + name)
    seen.update((key, secret))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    for name in ('staging', 'dev'):
        group.add_argument('--' + name, dest='environment', action='store_const', const=name, default='production')
    name = parser.parse_args().environment
    # Compare with the committed values before writing or generating anything.
    if subprocess.run([sys.executable, ROOT / 'scripts/csk', 'secrets', 'verify', name]).returncode:
        sys.exit(1)
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    env = Environment(name)
    print(f'Writing {OUT}/*{env.suffix}.env')

    # The apps first: DATABASES and STORAGE_BUCKETS are built from their files.
    seen = set()
    seen_cookies = set()
    for other in ('dev', 'staging', 'production'):
        if other != name:
            suffix = '' if other == 'production' else '-' + other
            for app in APPS:
                prior = read_env(OUT / f'{app}{suffix}.env')
                seen.update(prior.get(k) for k in ('S3_ACCESS_KEY_ID', 'S3_SECRET_ACCESS_KEY'))
            for app, (cookie_field, _) in COOKIE_KEYS.items():
                prior = read_env(OUT / f'{app}{suffix}.env')
                if prior.get(cookie_field):
                    seen_cookies.add(prior[cookie_field])
    databases, buckets = [], []
    for app, database in APPS.items():
        env.render(app, 'base')
        values = env.read(app)
        check_storage(name, app, values, seen)
        check_cookie(name, app, values, seen_cookies)
        passwords = [values.get('POSTGRES_PASSWORD', ''), values.get('POSTGRES_APP_PASSWORD', '')]
        databases.append(','.join([database, passwords[0], *filter(None, passwords[1:])]))
        buckets.append(','.join([app, values.get('S3_ACCESS_KEY_ID', ''), values.get('S3_SECRET_ACCESS_KEY', '')]))
    env.derived = {'DATABASES': ' '.join(databases), 'STORAGE_BUCKETS': ' '.join(buckets)}
    if name != 'dev':
        env.render('drizzle-gateway', 'infrastructure')
    env.render('postgres', 'infrastructure')
    env.render('storage', 'infrastructure')
    check_storage(name, 'storage', env.read('storage'), seen)
    if name != 'dev':  # it has no database or bucket, and no stack on dev
        env.render('csk-ops', 'base')
        check_cookie(name, 'csk-ops', env.read('csk-ops'), seen_cookies)
    if name == 'production':  # one of each serves the other environments too
        env.render('observability', 'infrastructure')
        env.render('mailpit', 'infrastructure')
    print(f"""
Fill in what's still empty by hand: each stack.env.example says where each value comes from, and
docs/credentials.md says where each account comes from.
Run scripts/csk secrets encrypt {name}, review, commit and push, then use Portainer plan/apply (docs/environment.md).""")


if __name__ == '__main__':
    main()
