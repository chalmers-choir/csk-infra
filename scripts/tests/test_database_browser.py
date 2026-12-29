"""Exercise the real provision script and pinned GitHub proxy against disposable data."""
import http.cookiejar
import http.server
import json
import re
import socket
import subprocess
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POSTGRES = ROOT / 'infrastructure/postgres/compose.yml'
GATEWAY = ROOT / 'infrastructure/drizzle-gateway/compose.yml'
PASSWORD = 'a' * 32
DATABASES = ('csk_hub', 'csk_bookie', 'csk_klokkylen', 'csk_utantill', 'csk_sangkor')
READ = {
    'csk_hub': ('public."group"', 'public.choir', 'public.section', 'public.absence_reason'),
    'csk_bookie': ('public.events', 'public.performances', 'public.venues'),
    'csk_klokkylen': ('klokkylen.products', 'klokkylen.product_tags', 'klokkylen.product_barcodes', 'klokkylen.tags'),
    'csk_sangkor': ('public.bookie_feed_snapshot',),
}
EDIT = {'public.venues', 'klokkylen.tags'}
PRIVATE = ('public.auth_session', 'public.auth_login', 'public.auth_logout', 'public.storage_file',
           'public.message', 'public.bookings', 'public.tickets', 'public.takes', 'public.songs',
           'public.new_sensitive_table', 'drizzle.__drizzle_migrations')


def docker(*args, check=True, **kwargs):
    return subprocess.run(['docker', *args], text=True, capture_output=True, check=check, **kwargs)


def image(path, fragment):
    return next(line.strip().removeprefix('image: ') for line in path.read_text().splitlines()
                if line.strip().startswith('image: ') and fragment in line)


class DatabaseGrants(unittest.TestCase):
    def test_provision_roles(self):
        name = 'gateway-db-test-' + uuid.uuid4().hex[:10]
        docker('run', '--detach', '--rm', '--name', name, '--hostname', 'csk-postgres',
               '-e', f'POSTGRES_PASSWORD={PASSWORD}', image(POSTGRES, 'postgres:'))
        self.addCleanup(docker, 'rm', '-f', name, check=False)
        for _ in range(60):
            if docker('exec', name, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres', check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            self.fail('Disposable PostgreSQL did not start')

        def psql(db, role, query, allowed=True):
            result = docker('exec', '-e', f'PGPASSWORD={PASSWORD}', name, 'psql', '-X', '-h', '127.0.0.1',
                            '-U', role, '-d', db, '-v', 'ON_ERROR_STOP=1', '-c', query, check=False)
            self.assertEqual(result.returncode == 0, allowed, result.stderr or query)
            return result

        # The real Portainer config is an inline shell script; Compose unescapes $$ to $.
        content = POSTGRES.read_text().split('    content: |\n', 1)[1].split('\nvolumes:', 1)[0]
        provision = '\n'.join(line[6:] for line in content.splitlines()).replace('$$', '$') + '\n'
        databases = ' '.join(f'{db},{PASSWORD},{PASSWORD}' for db in DATABASES)

        def configure(enabled, network):
            docker('exec', '-i', '-e', f'POSTGRES_ADMIN_PASSWORD={PASSWORD}', '-e', f'DATABASES={databases}',
                   '-e', f'BROWSER_ENABLED={enabled}', '-e', f'BROWSER_PASSWORD={PASSWORD}',
                   '-e', f'BROWSER_DATABASE_NETWORK={network}', name, 'sh', '-s', input=provision)

        configure('false', 'csk-database')
        for db in DATABASES:
            if db == 'csk_klokkylen':
                psql(db, db, 'CREATE SCHEMA klokkylen')
            for table in (*READ.get(db, ()), *PRIVATE):
                psql(db, db, f'CREATE TABLE {table} (value text); INSERT INTO {table} VALUES (\'synthetic\')')

        for network, role in [('csk-staging-database', 'csk_browser_staging'),
                              ('csk-dev-database', 'csk_browser_dev'),
                              ('csk-database', 'csk_browser_readonly')]:
            configure('true', network)
            for db, tables in READ.items():
                for table in tables:
                    psql(db, role, f'SELECT * FROM {table}')
                    can_edit = role != 'csk_browser_readonly' and table in EDIT
                    psql(db, role, f"SET default_transaction_read_only=off; INSERT INTO {table} VALUES ('test')", can_edit)
                    psql(db, role, f"SET default_transaction_read_only=off; UPDATE {table} SET value='test'", can_edit)
                    psql(db, role, f'SET default_transaction_read_only=off; DELETE FROM {table}', False)
                for table in PRIVATE:
                    psql(db, role, f'SELECT * FROM {table}', False)
                psql(db, role, 'SET default_transaction_read_only=off; CREATE TABLE public.other (id int)', False)
            psql('csk_utantill', role, 'SELECT 1', False)
            for other in {'csk_browser_readonly', 'csk_browser_staging', 'csk_browser_dev'} - {role}:
                psql('csk_hub', other, 'SELECT 1', False)
            psql('csk_hub', 'csk_hub', 'CREATE TABLE IF NOT EXISTS public.future (id int)')
            psql('csk_hub', role, 'SELECT * FROM public.future', False)
            configure('true', network)
            psql('csk_hub', role, 'SELECT * FROM public.future', False)
            if role == 'csk_browser_dev':
                psql('csk_bookie', 'csk_bookie',
                     "DROP SCHEMA public CASCADE; CREATE SCHEMA public; "
                     "CREATE TABLE public.venues (value text); CREATE TABLE public.events (value text); "
                     "CREATE TABLE public.performances (value text); "
                     "CREATE TABLE public.auth_session (value text); "
                     "SELECT drizzle.refresh_browser_grants('csk_browser_dev')")
                psql('csk_bookie', role, "INSERT INTO public.venues VALUES ('synthetic')")
                psql('csk_bookie', role, 'SELECT * FROM public.auth_session', False)
                psql('csk_bookie', role, "SELECT drizzle.refresh_browser_grants('csk_browser_dev')", False)
                configure('false', network)
                psql('csk_bookie', 'csk_bookie', "SELECT drizzle.refresh_browser_grants('')")
                psql('csk_bookie', role, 'SELECT 1', False)
                # Restore the synthetic private tables for the next tier.
                for table in PRIVATE:
                    if table.startswith('public.') and table != 'public.auth_session':
                        psql('csk_bookie', 'csk_bookie', f'CREATE TABLE {table} (value text)')

        configure('false', 'csk-database')
        for role in ('csk_browser_readonly', 'csk_browser_staging', 'csk_browser_dev'):
            psql('csk_hub', role, 'SELECT 1', False)
        # The existing runtime role must still read the application's normal tables.
        psql('csk_bookie', 'csk_bookie_app', 'SELECT * FROM public.events')


class NonProductionNetwork(unittest.TestCase):
    def test_network_qualified_postgres_and_unavailable_dev(self):
        prefix = 'gateway-network-' + uuid.uuid4().hex[:10]
        stage, dev = prefix + '-stage', prefix + '-dev'
        for network in (stage, dev):
            docker('network', 'create', '--internal', network)
            self.addCleanup(docker, 'network', 'rm', network, check=False)
        database_image = image(POSTGRES, 'postgres:')
        for network, database in ((stage, 'staging'), (dev, 'dev')):
            name = prefix + '-' + database
            docker('run', '--detach', '--name', name, '--network', network, '--network-alias', 'csk-postgres',
                   '-e', f'POSTGRES_PASSWORD={PASSWORD}', '-e', f'POSTGRES_DB={database}', database_image)
            self.addCleanup(docker, 'rm', '-f', name, check=False)
            for _ in range(60):
                if docker('exec', name, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres', check=False).returncode == 0:
                    break
                time.sleep(1)
            else:
                self.fail('Disposable database did not start')
        client = prefix + '-client'
        docker('run', '--detach', '--name', client, '--network', stage, '--entrypoint', 'sleep', database_image, '600')
        self.addCleanup(docker, 'rm', '-f', client, check=False)
        docker('network', 'connect', dev, client)

        def read(network, database):
            result = docker('exec', '-e', f'PGPASSWORD={PASSWORD}', client, 'psql', '-X', '-tA',
                            '-h', f'csk-postgres.{network}', '-U', 'postgres', '-d', database,
                            '-c', 'SELECT current_database()')
            self.assertEqual(result.stdout.strip(), database)

        read(stage, 'staging')
        read(dev, 'dev')
        docker('stop', prefix + '-dev')
        read(stage, 'staging')
        # The staging Gateway must still serve its password page while DEV PostgreSQL is down.
        gw = prefix + '-gateway'
        docker('run', '--detach', '--name', gw, '--network', stage, '--tmpfs', '/app',
               '-e', 'PORT=4983', '-e', 'STORE_PATH=/app',
               '-e', f'MASTERPASS={PASSWORD}',
               '-e', f'DATABASE_URL_STAGING_SAMPLE=postgres://postgres:{PASSWORD}@csk-postgres.{stage}:5432/staging',
               '-e', f'DATABASE_URL_DEV_SAMPLE=postgres://postgres:disabled@csk-postgres.{dev}:5432/dev',
               image(GATEWAY, 'drizzle-team/gateway'))
        self.addCleanup(docker, 'rm', '-f', gw, check=False)
        docker('network', 'connect', dev, gw)
        for _ in range(60):
            response = docker('exec', client, 'wget', '-q', '-O', '-', f'http://{gw}:4983/', check=False)
            if response.returncode == 0:
                break
            time.sleep(1)
        else:
            self.fail('Gateway unavailable with DEV PostgreSQL stopped: ' + docker('logs', gw, check=False).stdout)



class GithubFixture(http.server.BaseHTTPRequestHandler):
    """A local GitHub API substitute; no real accounts, tokens or outbound traffic."""
    team = 'other-team'
    upstream_requests = 0

    def log_message(self, *_):
        pass

    def json(self, value):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_POST(self):
        self.rfile.read(int(self.headers.get('content-length', '0')))
        self.json({'access_token': 'synthetic', 'token_type': 'bearer', 'scope': 'user:email,read:org'})

    def do_GET(self):
        uri = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(uri.query)
        if uri.path == '/authorize':
            target = query['redirect_uri'][0] + '?' + urllib.parse.urlencode({'state': query['state'][0], 'code': 'test'})
            self.send_response(302)
            self.send_header('Location', target)
            self.end_headers()
        elif uri.path == '/user/orgs':
            self.json([] if query.get('page') == ['2'] else [{'login': 'chalmers-choir'}])
        elif uri.path == '/user/teams':
            self.json([] if query.get('page') == ['2'] else [
                {'slug': self.team, 'organization': {'login': 'chalmers-choir'}}])
        elif uri.path == '/user/emails':
            self.json([{'email': 'member@example.test', 'verified': True, 'primary': True}])
        elif uri.path == '/user':
            self.json({'login': 'test-member'})
        else:
            if uri.path == '/upstream':
                type(self).upstream_requests += 1
            self.json({'fixture': uri.path})


class ProxyAccess(unittest.TestCase):
    def test_github_team_gate(self):
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), GithubFixture)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        provider = f'http://127.0.0.1:{server.server_port}'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        proxy = f'http://127.0.0.1:{port}'
        name = 'gateway-proxy-test-' + uuid.uuid4().hex[:10]
        config = dict(re.findall(r'^      (OAUTH2_PROXY_[A-Z_]+): (.+)$', GATEWAY.read_text(), re.MULTILINE))
        self.assertEqual(config['OAUTH2_PROXY_GITHUB_ORG'], 'chalmers-choir')
        self.assertEqual(config['OAUTH2_PROXY_GITHUB_TEAM'], 'webmasters-active')
        self.assertFalse({'OAUTH2_PROXY_GITHUB_USER', 'OAUTH2_PROXY_GITHUB_REPO',
                          'OAUTH2_PROXY_SKIP_AUTH_ROUTES'} & config.keys())
        # Keep the real provider, team and cookie policy; only replace addresses and test credentials.
        config.update(OAUTH2_PROXY_HTTP_ADDRESS=f'127.0.0.1:{port}',
                      OAUTH2_PROXY_UPSTREAMS=provider, OAUTH2_PROXY_REDIRECT_URL=proxy + '/oauth2/callback',
                      OAUTH2_PROXY_LOGIN_URL=provider + '/authorize', OAUTH2_PROXY_REDEEM_URL=provider + '/token',
                      OAUTH2_PROXY_VALIDATE_URL=provider, OAUTH2_PROXY_CLIENT_ID='synthetic',
                      OAUTH2_PROXY_CLIENT_SECRET='synthetic', OAUTH2_PROXY_COOKIE_SECRET=PASSWORD,
                      OAUTH2_PROXY_COOKIE_SECURE='false', OAUTH2_PROXY_COOKIE_NAME='fixture-session')
        env = [part for key, val in config.items() for part in ('-e', f'{key}={val.strip(chr(34))}')]
        docker('run', '--detach', '--rm', '--network', 'host', '--name', name, *env, image(GATEWAY, 'oauth2-proxy'))
        self.addCleanup(docker, 'rm', '-f', name, check=False)
        for _ in range(30):
            try:
                urllib.request.urlopen(proxy + '/ping', timeout=1).close()
                break
            except OSError:
                time.sleep(1)
        else:
            self.fail('Pinned proxy did not start: ' + docker('logs', name, check=False).stderr)

        def browser():
            return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

        GithubFixture.upstream_requests = 0
        GithubFixture.team = 'other-team'
        with self.assertRaises(urllib.error.HTTPError):
            browser().open(proxy + '/oauth2/start?rd=/upstream', timeout=10)
        self.assertEqual(GithubFixture.upstream_requests, 0)

        GithubFixture.team = 'webmasters-active'
        with browser().open(proxy + '/oauth2/start?rd=/upstream', timeout=10) as result:
            self.assertEqual(json.load(result), {'fixture': '/upstream'})
        self.assertEqual(GithubFixture.upstream_requests, 1)


if __name__ == '__main__':
    unittest.main()
