"""Exercise the real PostgreSQL provision script against a disposable database."""
import subprocess
import time
import unittest
import uuid
from pathlib import Path

POSTGRES = Path(__file__).resolve().parents[2] / 'infrastructure/postgres/compose.yml'
PASSWORD = 'a' * 32
DATABASES = ('csk_hub', 'csk_bookie', 'csk_klokkylen', 'csk_utantill', 'csk_sangkor')


def docker(*args, check=True, **kwargs):
    return subprocess.run(['docker', *args], text=True, capture_output=True, check=check, **kwargs)


class DatabaseGrants(unittest.TestCase):
    def test_app_and_owner_permissions(self):
        content = POSTGRES.read_text()
        image = next(line.strip().removeprefix('image: ') for line in content.splitlines()
                     if line.strip().startswith('image: postgres:'))
        name = 'postgres-grants-test-' + uuid.uuid4().hex[:10]
        docker('run', '--detach', '--rm', '--name', name, '--hostname', 'csk-postgres',
               '-e', f'POSTGRES_PASSWORD={PASSWORD}', image)
        self.addCleanup(docker, 'rm', '-f', name, check=False)
        for _ in range(60):
            if docker('exec', name, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres', check=False).returncode == 0:
                break
            time.sleep(1)
        else:
            self.fail('Disposable PostgreSQL did not start')

        def psql(db, role, query, allowed=True):
            result = docker('exec', '-e', f'PGPASSWORD={PASSWORD}', name, 'psql', '-X', '-At',
                            '-h', '127.0.0.1', '-U', role, '-d', db, '-v', 'ON_ERROR_STOP=1',
                            '-c', query, check=False)
            self.assertEqual(result.returncode == 0, allowed, result.stderr or query)
            return result.stdout.strip()

        block = content.split('    content: |\n', 1)[1].split('\nvolumes:', 1)[0]
        provision = '\n'.join(line[6:] for line in block.splitlines()).replace('$$', '$') + '\n'
        databases = ' '.join(f'{db},{PASSWORD},{PASSWORD}' for db in DATABASES)

        def configure():
            docker('exec', '-i', '-e', f'POSTGRES_ADMIN_PASSWORD={PASSWORD}', '-e', f'DATABASES={databases}',
                   name, 'sh', '-s', input=provision)

        configure()
        for db in DATABASES:
            psql(db, db, 'CREATE SCHEMA app_data; CREATE TABLE app_data.items (id serial, value text)')
            psql(db, db, 'CREATE TABLE drizzle.__drizzle_migrations (id int)')
            psql(db, db + '_app', "INSERT INTO app_data.items (value) VALUES ('synthetic')")
            psql(db, db + '_app', 'SELECT * FROM drizzle.__drizzle_migrations', False)
            psql(db, db + '_app', 'CREATE TABLE app_data.forbidden (id int)', False)
            psql(db, db + '_app', 'TRUNCATE app_data.items', False)
            other = next(d for d in DATABASES if d != db)
            psql(other, db + '_app', 'SELECT 1', False)
            psql(other, db, 'SELECT 1', False)

        # A repeat deployment keeps rows, restores existing grants and preserves isolation.
        configure()
        for db in DATABASES:
            app = db + '_app'
            self.assertEqual(psql(db, app, 'SELECT value FROM app_data.items'), 'synthetic')
            psql(db, app, "UPDATE app_data.items SET value='updated'")
            psql(db, app, 'DELETE FROM app_data.items')
            psql(db, app, 'SELECT * FROM drizzle.__drizzle_migrations', False)


if __name__ == '__main__':
    unittest.main()
