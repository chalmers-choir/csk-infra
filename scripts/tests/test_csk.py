"""Offline integration tests. All remote calls use the fixture below."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))['main'].__globals__


class TestPortfolioServiceClients(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'setup/service-clients.py'))
        self.apps = self.helper['APPS']
        for tier in ('dev', 'staging', 'production'):
            suffix = '' if tier == 'production' else '-' + tier
            for app in self.helper['HOSTS']:
                if app == 'csk-ops' and tier == 'dev':
                    continue
                file = self.root / f'{app}{suffix}.env'
                env = {'PUBLIC_HOST': self.helper['host'](app, tier), 'OIDC_CLIENT_ID': f'{app}-{tier}-login',
                       'OIDC_CLIENT_SECRET': f'{app}-{tier}-secret', 'COOKIE_SECRET': f'{app}-{tier}-cookie'}
                if app == 'csk-bookie':
                    env.update(API_CLIENT_ID=f'{tier}-bookie-api', API_CLIENT_SECRET=f'{tier}-bookie-secret')
                file.write_text(''.join(f'{key}={value}\n' for key, value in env.items()))
        self.hub = self.root / 'csk-hub-dev.env'

    def test_dev_seed_generation_preserves_credentials_and_reruns(self):
        self.assertTrue(self.helper['sync_dev'](self.root))
        files, settings = self.helper['read_settings'](self.root, 'dev')
        seed = json.loads(settings['csk-hub']['DEMO_SERVICE_CLIENTS'])
        self.assertEqual(set(seed), set(self.apps))
        self.assertEqual(len({value for pair in seed.values() for value in pair.values()}), 8)
        for app in self.apps:
            self.assertEqual(self.helper['pair_from'](settings[app], app), seed[app])
            self.assertEqual(files[app].stat().st_mode & 0o777, 0o600)
        self.assertEqual(settings['csk-bookie']['API_CLIENT_ID'], 'dev-bookie-api')
        before = {app: file.read_bytes() for app, file in files.items()}
        self.assertFalse(self.helper['sync_dev'](self.root))
        self.assertEqual({app: file.read_bytes() for app, file in files.items()}, before)
        self.assertEqual(self.helper['dev_pairs'](settings), seed)

    def test_mismatch_partial_reuse_or_invalid_seed_changes_nothing(self):
        self.helper['sync_dev'](self.root)
        files, settings = self.helper['read_settings'](self.root, 'dev')
        file = files['klokkylen']
        original = file.read_text()
        for bad in ('different-id', '', settings['csk-bookie']['API_CLIENT_ID']):
            file.write_text(original.replace(settings['klokkylen']['API_CLIENT_ID'], bad))
            before = {app: file.read_bytes() for app, file in files.items()}
            with self.assertRaises(SystemExit):
                self.helper['sync_dev'](self.root)
            self.assertEqual({app: file.read_bytes() for app, file in files.items()}, before)
        file.write_text(original)
        text = self.hub.read_text()
        for bad in ('null', '{broken', '{"wrong":{"clientId":"id","clientSecret":"secret"}}'):
            self.hub.write_text(text.replace(settings['csk-hub']['DEMO_SERVICE_CLIENTS'], bad))
            before = {app: file.read_bytes() for app, file in files.items()}
            with self.assertRaises(SystemExit):
                self.helper['sync_dev'](self.root)
            self.assertEqual({app: file.read_bytes() for app, file in files.items()}, before)

    def test_dev_generator_collects_restored_pairs_and_rejects_conflicts(self):
        self.helper['sync_dev'](self.root)
        _, settings = self.helper['read_settings'](self.root, 'dev')
        settings['csk-hub'].update(VAPID_PUBLIC_KEY='public', VAPID_PRIVATE_KEY='private')
        gen = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'secrets/generate-secrets.py'))
        with patch.object(gen['Environment'], 'read', lambda _, app: settings.get(app, {})):
            self.assertEqual(json.loads(gen['Environment']('dev').derived['DEMO_SERVICE_CLIENTS']),
                             json.loads(settings['csk-hub']['DEMO_SERVICE_CLIENTS']))
            settings['utantill']['API_CLIENT_ID'] = 'different-id'
            with self.assertRaisesRegex(SystemExit, 'credentials differ'):
                gen['Environment']('dev')

    def test_generator_rejects_partial_portfolio_and_wizard_recovers(self):
        file = self.root / 'klokkylen-dev.env'
        file.write_text(file.read_text() + 'API_CLIENT_ID=existing-id\nAPI_CLIENT_SECRET=existing-secret\n')
        _, settings = self.helper['read_settings'](self.root, 'dev')
        with self.assertRaisesRegex(SystemExit, 'Incomplete DEV service client portfolio'):
            self.helper['dev_pairs'](settings)
        self.helper['sync_dev'](self.root)
        _, settings = self.helper['read_settings'](self.root, 'dev')
        self.assertEqual(self.helper['pair_from'](settings['klokkylen'], 'klokkylen'),
                         {'clientId': 'existing-id', 'clientSecret': 'existing-secret'})
        self.assertEqual(set(self.helper['dev_pairs'](settings)), set(self.apps))

    def test_staging_manual_pair_no_reuse_or_rotation(self):
        update = self.helper['update']
        files, settings = self.helper['read_settings'](self.root, 'staging')
        before = files['csk-hub'].read_bytes()
        for pair in ({'clientId': 'staging-bookie-api', 'clientSecret': 'other-secret'},
                     {'clientId': 'new-id', 'clientSecret': settings['utantill']['COOKIE_SECRET']}):
            with self.assertRaises(SystemExit):
                update(self.root, 'staging', 'csk-hub', pair)
            self.assertEqual(files['csk-hub'].read_bytes(), before)
        self.assertTrue(update(self.root, 'staging', 'csk-hub', {'clientId': 'hub-api', 'clientSecret': 'hub-secret'}))
        self.assertFalse(update(self.root, 'staging', 'csk-hub', {'clientId': 'hub-api', 'clientSecret': 'hub-secret'}))
        with self.assertRaises(SystemExit):
            update(self.root, 'staging', 'csk-hub', {'clientId': 'rotation', 'clientSecret': 'rotation-secret'})
        self.assertNotIn('API_CLIENT_ID', cli['env_file'](self.root / 'csk-hub.env'))


class TestBookieServiceClient(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = Path(__file__).resolve().parents[1] / 'setup/bookie-service-client.py'
        self.helper = runpy.run_path(str(self.source))
        self.hub = self.root / 'csk-hub-dev.env'
        self.hub.write_text('PUBLIC_HOST=dev-portal.chalmerssangkor.se\n'
                            'DEMO_SIGN_IN_CLIENTS=csk-bookie,https://dev-bookie.chalmerssangkor.se,login-id,login-secret\n')
        self.dev = self.create_bookie('dev')
        self.staging = self.create_bookie('staging')
        self.production = self.create_bookie('production')

    def create_bookie(self, tier):
        prefix = '' if tier == 'production' else tier + '-'
        suffix = '' if tier == 'production' else '-' + tier
        file = self.root / f'csk-bookie{suffix}.env'
        file.write_text(f'PUBLIC_HOST={prefix}bookie.chalmerssangkor.se\n'
                        'OIDC_CLIENT_ID=login-id\nOIDC_CLIENT_SECRET=login-secret\n'
                        'COOKIE_SECRET=cookie-key\nAPI_CLIENT_ID=\nAPI_CLIENT_SECRET=\n')
        return file

    def test_dev_generation_reuse_and_mismatch(self):
        self.assertTrue(self.helper['sync_dev'](self.dev, self.hub))
        pair = self.helper['bookie_settings'](self.dev, 'dev')[1]
        self.assertEqual(json.loads(cli['env_file'](self.hub)['DEMO_BOOKIE_SERVICE_CLIENT']), pair)
        self.assertNotEqual(pair['clientId'], pair['clientSecret'])
        self.assertTrue(all(len(v) >= 43 for v in pair.values()))
        self.assertEqual(cli['env_file'](self.dev)['OIDC_CLIENT_ID'], 'login-id')
        self.assertEqual(self.dev.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.hub.stat().st_mode & 0o777, 0o600)
        original = self.dev.read_bytes(), self.hub.read_bytes()
        self.assertFalse(self.helper['sync_dev'](self.dev, self.hub))
        self.assertEqual((self.dev.read_bytes(), self.hub.read_bytes()), original)
        self.dev.write_text(self.dev.read_text().replace(pair['clientId'], 'other-id'))
        original = self.dev.read_bytes(), self.hub.read_bytes()
        with self.assertRaisesRegex(SystemExit, 'credentials differ'):
            self.helper['sync_dev'](self.dev, self.hub)
        self.assertEqual((self.dev.read_bytes(), self.hub.read_bytes()), original)

    def test_manual_service_credentials_preserve_login_and_reject_reuse(self):
        update = self.helper['update']
        before = self.staging.read_bytes()
        for pair in [{'clientId': 'login-id', 'clientSecret': 'new-secret'},
                     {'clientId': 'new-id', 'clientSecret': 'cookie-key'},
                     {'clientId': 'new-id', 'clientSecret': 'bad whitespace'},
                     {'clientId': 'new-id', 'clientSecret': 'new-id'}]:
            with self.assertRaises(SystemExit):
                update(self.staging, 'staging', pair)
            self.assertEqual(self.staging.read_bytes(), before)
        with self.assertRaises(SystemExit):
            update(self.staging, 'production', {'clientId': 'new-id', 'clientSecret': 'new-secret'})
        self.assertTrue(update(self.staging, 'staging', {'clientId': 'new-id', 'clientSecret': 'new-secret'}))
        self.assertEqual(cli['env_file'](self.staging)['OIDC_CLIENT_SECRET'], 'login-secret')
        with self.assertRaisesRegex(SystemExit, 'Confirm replacement'):
            update(self.staging, 'staging', {'clientId': 'other-id', 'clientSecret': 'other-secret'})
        self.assertEqual(cli['env_file'](self.production)['API_CLIENT_ID'], '')

    def test_dev_seed_refuses_ops_reuse_and_partial_pairs(self):
        pair = {'clientId': 'ops-id', 'clientSecret': 'ops-secret'}
        self.hub.write_text(self.hub.read_text() + 'DEMO_OPS_SERVICE_CLIENT=' + json.dumps(pair) + '\n'
                            + 'DEMO_BOOKIE_SERVICE_CLIENT=' + json.dumps(pair) + '\n')
        original = self.dev.read_bytes(), self.hub.read_bytes()
        with self.assertRaises(SystemExit):
            self.helper['sync_dev'](self.dev, self.hub)
        self.assertEqual((self.dev.read_bytes(), self.hub.read_bytes()), original)
        self.dev.write_text(self.dev.read_text().replace('API_CLIENT_ID=', 'API_CLIENT_ID=only-id'))
        with self.assertRaisesRegex(SystemExit, 'Incomplete'):
            self.helper['sync_dev'](self.dev, self.hub)

    def test_generator_uses_only_login_pair_for_demo_sign_in(self):
        generator = runpy.run_path(str(self.source.parents[1] / 'secrets/generate-secrets.py'))
        env = generator['Environment'].__new__(generator['Environment'])
        env.name, env.suffix = 'dev', '-dev'
        data = {'PUBLIC_HOST': 'dev-bookie.chalmerssangkor.se', 'OIDC_CLIENT_ID': 'login-id',
                'OIDC_CLIENT_SECRET': 'login-secret', 'API_CLIENT_ID': 'service-id',
                'API_CLIENT_SECRET': 'service-secret'}
        env.read = lambda app: data if app == 'csk-bookie' else {}
        self.assertEqual(env.sign_in_clients(), 'csk-bookie,https://dev-bookie.chalmerssangkor.se,login-id,login-secret')

    def test_generator_derives_matching_seed_and_rejects_mismatch(self):
        generator = runpy.run_path(str(self.source.parents[1] / 'secrets/generate-secrets.py'))
        pair = {'clientId': 'service-id', 'clientSecret': 'service-secret'}
        bookie = {'PUBLIC_HOST': 'dev-bookie.chalmerssangkor.se', 'API_CLIENT_ID': pair['clientId'],
                  'API_CLIENT_SECRET': pair['clientSecret'], 'OIDC_CLIENT_ID': 'login-id',
                  'OIDC_CLIENT_SECRET': 'login-secret'}
        hub = {'VAPID_PUBLIC_KEY': 'fixture-public', 'VAPID_PRIVATE_KEY': 'fixture-private'}
        Environment = generator['Environment']
        with patch.object(Environment, 'read', lambda _, app: {'csk-bookie': bookie, 'csk-hub': hub}.get(app, {})):
            env = Environment('dev')
            self.assertEqual(json.loads(env.derived['DEMO_BOOKIE_SERVICE_CLIENT']), pair)
            hub['DEMO_BOOKIE_SERVICE_CLIENT'] = json.dumps(pair)
            self.assertEqual(json.loads(Environment('dev').derived['DEMO_BOOKIE_SERVICE_CLIENT']), pair)
            hub['DEMO_BOOKIE_SERVICE_CLIENT'] = json.dumps({'clientId': 'wrong-id', 'clientSecret': 'wrong-secret'})
            with self.assertRaisesRegex(SystemExit, 'credentials differ'):
                Environment('dev')
            bookie['API_CLIENT_SECRET'] = ''
            with self.assertRaisesRegex(SystemExit, 'Invalid Bookie service pair'):
                Environment('dev')

    def test_wizard_dev_and_staging_no_secret_output(self):
        root = self.root / 'wizard'
        setup = root / 'scripts/setup'
        setup.mkdir(parents=True)
        for name in ('bookie-service-client.py', 'wizard-library.sh', 'wizard-bookie-service-client.sh'):
            shutil.copy(self.source.parent / name, setup)
        shutil.copy(self.source.parents[1] / 'csk', root / 'scripts')
        private = root / '.secrets'
        private.mkdir()
        for file in (self.dev, self.hub, self.staging, self.production):
            shutil.copy(file, private)
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        for name in ('wslview', 'explorer.exe', 'xdg-open', 'open'):
            stub = bin_dir / name
            stub.write_text('#!/bin/sh\nexit 0\n')
            stub.chmod(0o700)
        env = {**os.environ, 'PATH': str(bin_dir) + ':' + os.environ['PATH']}
        script = ['bash', str(setup / 'wizard-bookie-service-client.sh')]
        result = subprocess.run(script + ['--dev'], env=env, input='\n', capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        pair = self.helper['bookie_settings'](private / self.dev.name, 'dev')[1]
        self.assertEqual(json.loads(cli['env_file'](private / self.hub.name)['DEMO_BOOKIE_SERVICE_CLIENT']), pair)
        for value in pair.values():
            self.assertNotIn(value, result.stdout + result.stderr)
        result = subprocess.run(script + ['--staging'], env=env, input='\nfixture-id\nfixture-secret\n',
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('https://staging.chalmerssangkor.se', result.stdout)
        self.assertIn('api:website.revalidate', result.stdout)
        self.assertIn('Its machine grants must be unticked.', result.stdout)
        self.assertNotIn('fixture-secret', result.stdout + result.stderr)
        self.assertNotIn('fixture-id', result.stdout + result.stderr)
        self.assertEqual(cli['env_file'](private / self.staging.name)['API_CLIENT_ID'], 'fixture-id')
        self.assertEqual((private / self.production.name).read_bytes(), self.production.read_bytes())


class TestHubLoginWizard(unittest.TestCase):
    def test_standard_login_pairs_and_existing_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = Path(__file__).resolve().parents[1]
            for relative in ('setup/wizard-hub-clients.sh', 'setup/wizard-library.sh',
                             'release/check-deployment.py', 'release/releases.py'):
                target = root / 'scripts' / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(original / relative, target)
            private = root / '.secrets'
            private.mkdir()
            for app, host in [('csk-hub', 'staging-portal'), ('csk-bookie', 'staging-bookie'),
                              ('klokkylen', 'staging-klokkylen'), ('utantill', 'staging-utantill'),
                              ('chalmers-sangkor', 'staging'), ('csk-ops', 'staging-ops')]:
                file = private / f'{app}-staging.env'
                file.write_text(f'PUBLIC_HOST={host}.chalmerssangkor.se\n'
                                'OIDC_CLIENT_ID=existing-id\nOIDC_CLIENT_SECRET=existing-secret\n')
            before = {file: file.read_bytes() for file in private.iterdir()}
            command = ['bash', str(root / 'scripts/setup/wizard-hub-clients.sh'), '--staging']
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Every app already has a client', result.stdout)
            self.assertEqual({file: file.read_bytes() for file in private.iterdir()}, before)
            # For explicit replacement, avoid network and browser access with local no-op stubs.
            bin_dir = root / 'bin'
            bin_dir.mkdir()
            for name in ('curl', 'wslview', 'pbcopy'):
                stub = bin_dir / name
                stub.write_text('#!/bin/sh\nexit 0\n')
                stub.chmod(0o700)
            env = {**os.environ, 'PATH': str(bin_dir) + ':' + os.environ['PATH']}
            result = subprocess.run(command + ['csk-bookie'], env=env,
                                    input='\n\n\ny\nnew-id\nnew-secret\n\n\n',
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('new-secret', result.stdout + result.stderr)
            bookie = private / 'csk-bookie-staging.env'
            self.assertEqual(cli['env_file'](bookie), {
                'PUBLIC_HOST': 'staging-bookie.chalmerssangkor.se',
                'OIDC_CLIENT_ID': 'new-id', 'OIDC_CLIENT_SECRET': 'new-secret'})
            self.assertEqual({file: file.read_bytes() for file in private.iterdir() if file != bookie},
                             {file: content for file, content in before.items() if file != bookie})


class TestOpsServiceClient(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / 'csk-ops-staging.env'
        self.source = Path(__file__).resolve().parents[1] / 'setup/ops-service-client.py'
        self.helper = runpy.run_path(str(self.source))
        self.base = 'PUBLIC_HOST=staging-ops.chalmerssangkor.se\nOIDC_CLIENT_ID=login-id\nOIDC_CLIENT_SECRET=login-secret\nCOOKIE_SECRET=cookie-secret\n'
        self.file.write_text(self.base + 'DIAGNOSTICS_CLIENTS=\n')
        self.hub = self.file.parent / 'csk-hub-dev.env'
        self.hub_base = ('PUBLIC_HOST=dev-portal.chalmerssangkor.se\nBETTER_AUTH_SECRET=fixture-auth-secret\n'
                         'DEMO_SIGN_IN_CLIENTS=bookie,https://dev-bookie.chalmerssangkor.se,bookie-login,bookie-secret\n')
        self.hub.write_text(self.hub_base)

    def test_preserves_other_target_and_settings(self):
        update = self.helper['update']
        update(self.file, 'development', 'dev-id', 'dev-secret')
        update(self.file, 'staging', 'stage-id', 'stage-secret')
        expected = {'development': {'clientId': 'dev-id', 'clientSecret': 'dev-secret'},
                    'staging': {'clientId': 'stage-id', 'clientSecret': 'stage-secret'}}
        self.assertEqual(self.helper['settings'](self.file, 'staging')[1], expected)
        self.assertTrue(self.file.read_text().startswith(self.base))
        before = self.file.read_bytes()
        with self.assertRaises(SystemExit):
            update(self.file, 'staging', 'new-id', 'new-secret')
        self.assertEqual(self.file.read_bytes(), before)
        update(self.file, 'staging', 'new-id', 'new-secret', replace=True)
        expected['staging'] = {'clientId': 'new-id', 'clientSecret': 'new-secret'}
        self.assertEqual(self.helper['settings'](self.file, 'staging')[1], expected)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)

    def test_rejects_missing_invalid_and_reused_pair(self):
        update = self.helper['update']
        update(self.file, 'development', 'dev-id', 'dev-secret')
        before = self.file.read_bytes()
        for target, client_id, secret in [('production', 'id', 'secret'), ('staging', '', 'secret'),
                                          ('staging', 'id', ''), ('staging', 'login-id', 'new-secret'),
                                          ('staging', 'new-id', 'cookie-secret'), ('staging', 'dev-id', 'new-secret'),
                                          ('staging', 'new-id', 'dev-secret')]:
            with self.assertRaises(SystemExit):
                update(self.file, target, client_id, secret)
            self.assertEqual(self.file.read_bytes(), before)

    def wizard(self):
        root = self.file.parent
        scripts = root / 'scripts'
        setup = scripts / 'setup'
        setup.mkdir(parents=True)
        for name in ('ops-service-client.py', 'wizard-library.sh', 'wizard-ops-service-client.sh'):
            shutil.copy(self.source.parent / name, setup)
        shutil.copy(self.source.parents[1] / 'csk', scripts)
        secrets = root / '.secrets'
        secrets.mkdir()
        file = secrets / self.file.name
        file.write_text(self.file.read_text())
        (secrets / self.hub.name).write_text(self.hub.read_text())
        bin_dir = root / 'bin'
        bin_dir.mkdir()
        for name in ('wslview', 'explorer.exe', 'xdg-open', 'open'):
            stub = bin_dir / name
            stub.write_text('#!/bin/sh\nexit 0\n')
            stub.chmod(0o700)
        production = secrets / 'csk-ops.env'
        production.write_text(self.base + 'DIAGNOSTICS_CLIENTS=\n')
        environment = {**os.environ, 'PATH': str(bin_dir) + ':' + os.environ['PATH']}

        def run(target, user_input):
            command = ['bash', str(setup / 'wizard-ops-service-client.sh'), target]
            return subprocess.run(command, input=user_input, env=environment, capture_output=True, text=True)

        return run, file, production

    def test_wizard_generates_matching_dev_pair_and_reuses_it(self):
        self.helper['update'](self.file, 'staging', 'stage-id', 'stage-secret')
        run, file, production = self.wizard()
        hub = file.parent / self.hub.name
        before_production = production.read_bytes()
        result = run('--dev', '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('No browser registration', result.stdout)
        self.assertIn('portainer plan dev csk-hub-dev', result.stdout)
        self.assertIn('portainer plan staging csk-ops-staging', result.stdout)
        self.assertIn('https://dev.chalmerssangkor.se', result.stdout)
        self.assertIn('api:website.revalidate', result.stdout)
        self.assertIn('Do not create a duplicate', result.stdout)
        clients = self.helper['settings'](file, 'development')[1]
        pair = clients['development']
        for value in pair.values():
            self.assertRegex(value, r'^[A-Za-z0-9_-]{43,}$')
            self.assertNotIn(value, result.stdout + result.stderr)
        self.assertNotEqual(pair['clientId'], pair['clientSecret'])
        self.assertEqual(json.loads(cli['env_file'](hub)['DEMO_OPS_SERVICE_CLIENT']), pair)
        self.assertEqual(clients['staging'], {'clientId': 'stage-id', 'clientSecret': 'stage-secret'})
        self.assertNotIn('stage-secret', hub.read_text())
        self.assertTrue(hub.read_text().startswith(self.hub_base))
        self.assertTrue(file.read_text().startswith(self.base))
        self.assertEqual(production.read_bytes(), before_production)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(hub.stat().st_mode & 0o777, 0o600)
        before = file.read_bytes(), hub.read_bytes()
        result = run('--dev', '\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('No local settings changed', result.stdout)
        self.assertEqual((file.read_bytes(), hub.read_bytes()), before)
        for value in pair.values():
            self.assertNotIn(value, result.stdout + result.stderr)

    def test_dev_sync_adopts_one_existing_pair_but_refuses_mismatches(self):
        sync_dev = self.helper['sync_dev']
        self.helper['update'](self.file, 'development', 'old-dev-id', 'old-dev-secret')
        self.assertTrue(sync_dev(self.file, self.hub))
        pair = {'clientId': 'old-dev-id', 'clientSecret': 'old-dev-secret'}
        self.assertEqual(json.loads(cli['env_file'](self.hub)['DEMO_OPS_SERVICE_CLIENT']), pair)
        self.file.write_text(self.base + 'DIAGNOSTICS_CLIENTS=\n')
        self.assertTrue(sync_dev(self.file, self.hub))
        self.assertEqual(self.helper['settings'](self.file, 'development')[1]['development'], pair)
        self.helper['update'](self.file, 'development', 'different-dev-id', 'different-dev-secret', replace=True)
        before = self.file.read_bytes(), self.hub.read_bytes()
        with self.assertRaisesRegex(SystemExit, 'credentials differ'):
            sync_dev(self.file, self.hub)
        self.assertEqual((self.file.read_bytes(), self.hub.read_bytes()), before)

    def test_dev_sync_requires_both_correct_files_and_rejects_non_dev_credentials(self):
        sync_dev = self.helper['sync_dev']
        self.helper['update'](self.file, 'staging', 'stage-id', 'stage-secret')
        before = self.file.read_bytes()
        self.hub.unlink()
        with self.assertRaises(SystemExit):
            sync_dev(self.file, self.hub)
        self.assertEqual(self.file.read_bytes(), before)
        for value in ['null', '{broken-secret', '{"clientId":"stage-id","clientSecret":"stage-secret"}',
                      '{"clientId":"bookie-login","clientSecret":"other-secret"}',
                      '{"clientId":"other-id","clientSecret":"fixture-auth-secret"}']:
            self.hub.write_text(self.hub_base + 'DEMO_OPS_SERVICE_CLIENT=' + value + '\n')
            old_hub = self.hub.read_bytes()
            result = subprocess.run([sys.executable, self.source, 'sync-dev', self.file, 'development',
                                     '--hub-file', self.hub], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            for secret in ('broken-secret', 'stage-secret', 'bookie-login', 'fixture-auth-secret'):
                self.assertNotIn(secret, result.stdout + result.stderr)
            self.assertEqual((self.file.read_bytes(), self.hub.read_bytes()), (before, old_hub))

    def test_seed_setting_is_declared_only_for_dev_uploads(self):
        root = self.file.parent
        template = root / 'base/csk-hub/stack.env.example'
        template.parent.mkdir(parents=True)
        template.write_text('DEMO_OPS_SERVICE_CLIENT=\nDEMO_BOOKIE_SERVICE_CLIENT=\nDEMO_SERVICE_CLIENTS=\nA=\n')
        private = root / '.secrets'
        private.mkdir()
        pair = '{"clientId":"dev-id","clientSecret":"dev-secret"}'
        fields = {'DEMO_OPS_SERVICE_CLIENT': pair, 'DEMO_BOOKIE_SERVICE_CLIENT': pair,
                  'DEMO_SERVICE_CLIENTS': json.dumps({'csk-hub': json.loads(pair)}), 'A': 'example'}
        for name in ('csk-hub', 'csk-hub-staging', 'csk-hub-dev'):
            (private / (name + '.env')).write_text(''.join(f'{key}={value}\n' for key, value in fields.items()))
        with patch.dict(cli, ROOT=root):
            self.assertEqual(cli['local']('csk-hub-dev', template), fields)
            for name in ('csk-hub', 'csk-hub-staging'):
                with self.assertRaisesRegex(SystemExit, 'belongs only to csk-hub-dev'):
                    cli['local'](name, template)
        # A manually produced ciphertext cannot send this key to a non-DEV stack either.
        with patch.dict(cli, ROOT=root, committed=lambda *_: b'fixture',
                        metadata=lambda _: set(), recipients=lambda _: set(),
                        open_env=lambda *_: (b'', fields)):
            for env in ('production', 'staging', 'dev'):
                path = root / 'secrets' / env / 'csk-hub.enc.env'
                values, ignored, _ = cli['deployment_env'](path, template)
                self.assertEqual(values, fields if env == 'dev' else {'A': 'example'})
                self.assertEqual(ignored, [] if env == 'dev' else ['DEMO_BOOKIE_SERVICE_CLIENT', 'DEMO_OPS_SERVICE_CLIENT', 'DEMO_SERVICE_CLIENTS'])

    def test_wizard_registers_exact_resource_audiences_and_scopes_for_each_target(self):
        run, staging, production = self.wizard()
        for flag, target, prefix, website, file in [
            ('--staging', 'staging', 'staging-', 'staging.', staging),
            ('--production', 'production', '', '', production),
        ]:
            with self.subTest(target=target):
                result = run(flag, f'\n{target}-id\n{target}-secret\n')
                self.assertEqual(result.returncode, 0, result.stderr)
                for host, app in [
                    ('portal', 'csk-hub'),
                    ('bookie', 'csk-bookie'),
                    ('klokkylen', 'klokkylen'),
                    ('utantill', 'utantill'),
                ]:
                    self.assertIn(f'https://{prefix}{host}.chalmerssangkor.se — api:{app}.diagnostics.read',
                                  result.stdout)
                self.assertIn(f'https://{website}chalmerssangkor.se — api:chalmers-sangkor.diagnostics.read',
                              result.stdout)
                self.assertIn('without removing other scopes', result.stdout)
                self.assertIn(f'find the existing exact resource https://{website}chalmerssangkor.se', result.stdout)
                self.assertIn('api:website.revalidate', result.stdout)
                self.assertIn('do not create a duplicate or remove the Bookie grant', result.stdout)
                self.assertNotIn(f'{target}-secret', result.stdout + result.stderr)
                self.assertEqual(self.helper['settings'](file, target)[1][target],
                                 {'clientId': f'{target}-id', 'clientSecret': f'{target}-secret'})
        self.assertEqual(set(self.helper['settings'](staging, 'staging')[1]), {'staging'})
        self.assertEqual(set(self.helper['settings'](production, 'production')[1]), {'production'})

    def test_wizard_replaces_only_selected_target_when_confirmed(self):
        run, staging, _ = self.wizard()
        update = self.helper['update']
        update(staging, 'development', 'dev-id', 'dev-secret')
        update(staging, 'staging', 'staging-id', 'staging-secret')
        result = run('--staging', '\ny\nnew-id\nnew-secret\n')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('new-secret', result.stdout + result.stderr)
        self.assertEqual(self.helper['settings'](staging, 'staging')[1], {
            'development': {'clientId': 'dev-id', 'clientSecret': 'dev-secret'},
            'staging': {'clientId': 'new-id', 'clientSecret': 'new-secret'},
        })

    def test_refuses_invalid_json_without_echoing_secret(self):
        self.file.write_text(self.base + 'DIAGNOSTICS_CLIENTS={broken-secret\n')
        before = self.file.read_bytes()
        result = subprocess.run([sys.executable, self.source, 'check', self.file, 'staging'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('broken-secret', result.stdout + result.stderr)
        self.assertEqual(self.file.read_bytes(), before)


class TestCLI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'base/demo').mkdir(parents=True)
        (root / 'base/demo/stack.env.example').write_text('A=\nB=\nC=\n')
        (root / '.secrets').mkdir()
        self.env = root / '.secrets/demo-staging.env'
        self.env.write_text('A="secret value"\nB=\nC=x=y\n')
        self.stack = dict(Id=9, Name='demo-staging', Status=1, Type=2, EndpointId=3,
                          GitConfig=dict(URL='https://github.com/chalmers-choir/csk-infra.git',
                                         ReferenceName='refs/heads/main'),
                          EntryPoint='base/demo/compose.yml',
                          AdditionalFiles=['staging/demo/compose.yml'],
                          Env=[dict(name=k, value='original') for k in ('A', 'B', 'D')])
        self.writes = []
        self.root = root
        self.enc = root / 'secrets/staging/demo.enc.env'
        self.keys = [root / f'key{i}' for i in range(2)]
        for key in self.keys:
            subprocess.run(['age-keygen', '-o', key], check=True, capture_output=True)
        self.configure(self.keys)
        self.git('init', '-q')
        for mock in (patch.dict(cli, ROOT=root, request=self.request),
                     patch.dict(os.environ, clear=True, PATH=os.environ['PATH'], HOME=str(root),
                                PORTAINER_URL='https://portainer.test', PORTAINER_API_KEY='token',
                                SOPS_AGE_KEY_FILE=str(self.keys[0]))):
            mock.start()
            self.addCleanup(mock.stop)

    def request(self, host, auth, path, method='GET', body=None):
        if method != 'GET':
            self.writes.append((method, path))
        if host == 'portainer.test':
            self.assertEqual(auth, {'X-API-Key': 'token'})
            if method == 'PUT':
                self.assertEqual(path, '/api/stacks/9/git/redeploy?endpointId=3')
                self.stack['Env'] = body['Env']
                return {}
            return [self.stack] if path == '/api/stacks' else self.stack
        self.fail('Unexpected host')

    def test_stacks_that_serve_every_environment_are_production_only(self):
        for name in ('observability', 'mailpit'):
            (self.root / 'infrastructure' / name).mkdir(parents=True)
            (self.root / 'infrastructure' / name / 'stack.env.example').write_text('A=\n')
        self.assertEqual(set(cli['templates']('production')), {'demo', 'observability', 'mailpit'})
        self.assertEqual(set(cli['templates']('staging')), {'demo-staging'})
        self.assertEqual(set(cli['templates']('dev')), {'demo-dev'})

    def test_csk_ops_is_not_on_dev(self):
        (self.root / 'base/csk-ops').mkdir(parents=True)
        (self.root / 'base/csk-ops/stack.env.example').write_text('A=\n')
        self.assertEqual(set(cli['templates']('staging')), {'demo-staging', 'csk-ops-staging'})
        self.assertEqual(set(cli['templates']('dev')), {'demo-dev'})

    def configure(self, keys):
        recipients = [subprocess.check_output(['age-keygen', '-y', k], text=True).strip() for k in keys]
        config = json.loads(Path(__file__).resolve().parents[2].joinpath('.sops.yaml').read_text())
        config['creation_rules'][0]['age'] = ','.join(recipients)
        (self.root / '.sops.yaml').write_text(json.dumps(config))

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)

    def secrets(self, action, *flags):
        with patch.object(sys, 'argv', ['csk', 'secrets', action, 'staging', *flags]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                cli['main']()
            finally:
                self.output = out.getvalue()
                self.assertNotIn('secret value', self.output)

    def invoke(self, approval=None, flags=()):
        args = ['csk', 'portainer', 'plan' if approval is None else 'apply', 'staging', 'demo-staging']
        if approval is not None:
            args.extend(['--approve', approval])
        before = len(self.writes)
        with patch.object(sys, 'argv', args + list(flags)), contextlib.redirect_stdout(io.StringIO()) as out:
            cli['main']()
        self.assertNotIn('original', out.getvalue())
        self.assertNotIn('secret value', out.getvalue())
        if approval is None:
            self.assertEqual(before, len(self.writes))
            return json.loads(out.getvalue())

    def test_waits_for_a_running_deployment(self):
        self.publish()
        statuses = []

        def request(host, auth, path, method='GET', body=None):
            if path == '/api/stacks/9' and statuses:
                self.stack['Status'] = statuses.pop(0)
            return self.request(host, auth, path, method, body)

        with patch.dict(cli, request=request), patch('time.sleep') as sleep, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            statuses[:] = [3, 3, 1]
            digest = self.invoke()['digest']
            self.assertEqual(sleep.call_count, 2)
            self.assertIn('Waiting', err.getvalue())
            statuses[:] = [1, 3, 4]
            with self.assertRaisesRegex(SystemExit, 'values are stored, but the deployment failed'):
                self.invoke(digest)
            self.assertEqual(cli['remote_env'](self.stack)['A'], 'secret value')
            self.invoke()  # a failed stack can still get new values
            self.assertIn('last deployment of this stack failed', err.getvalue())
            self.stack['Status'] = 2
            with self.assertRaisesRegex(SystemExit, 'stopped'):
                self.invoke()
            self.stack['Status'] = 3
            with patch('time.monotonic', side_effect=[0, 1, 601]), self.assertRaisesRegex(SystemExit, 'still deploying'):
                self.invoke()

    def publish(self):
        self.secrets('encrypt')
        self.git('add', '.sops.yaml', 'secrets')
        self.git('-c', 'user.name=test', '-c', 'user.email=test@example.org',
                 'commit', '-qm', 'synthetic')

    def test_hub_dev_follows_dev_only(self):
        folder = self.root / 'base/csk-hub'
        folder.mkdir()
        (folder / 'stack.env.example').write_text('A=\n')
        (self.root / '.secrets/csk-hub-dev.env').write_text('A=updated\n')
        self.stack.update(Name='csk-hub-dev', EntryPoint='base/csk-hub/compose.yml',
                          AdditionalFiles=['dev/csk-hub/compose.yml'])
        args = ['csk', 'portainer', 'plan', 'dev', 'csk-hub-dev', '--local']
        with patch.object(sys, 'argv', args), contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit):
                cli['main']()
            self.stack['GitConfig']['ReferenceName'] = 'refs/heads/dev'
            cli['main']()
            digest = json.loads(out.getvalue())['digest']
            args[2] = 'apply'
            args.extend(['--approve', digest])
            cli['main']()
            self.assertEqual(cli['remote_env'](self.stack)['A'], 'updated')

    def test_shared_dev_settings_are_git_on_main(self):
        for shared in ('postgres', 'storage'):
            with self.subTest(shared=shared):
                folder = self.root / 'infrastructure' / shared
                folder.mkdir(parents=True)
                (folder / 'stack.env.example').write_text('A=\n')
                (self.root / f'.secrets/{shared}-dev.env').write_text('A=updated\n')
                self.stack.update(Name=f'{shared}-dev', GitConfig=None,
                                  EntryPoint=f'infrastructure/{shared}/compose.yml',
                                  AdditionalFiles=['dev/storage/compose.yml'] if shared == 'storage' else [],
                                  Env=[dict(name='A', value='old'), dict(name='EXTRA', value='keep')])

                def invoke(*flags):
                    action = 'apply' if flags else 'plan'
                    args = ['csk', 'portainer', action, 'dev', f'{shared}-dev', '--local', *flags]
                    with patch.object(sys, 'argv', args), contextlib.redirect_stdout(io.StringIO()) as out:
                        cli['main']()
                    return out.getvalue()

                with self.assertRaisesRegex(SystemExit, 'still pasted'):
                    invoke()
                self.stack['GitConfig'] = dict(URL='https://github.com/chalmers-choir/csk-infra.git',
                                               ReferenceName='refs/heads/dev')
                with self.assertRaisesRegex(SystemExit, 'on main'):
                    invoke()
                self.stack['GitConfig']['ReferenceName'] = 'refs/heads/main'
                digest = json.loads(invoke())['digest']
                original = self.stack['AdditionalFiles']
                self.stack['AdditionalFiles'] = ['wrong.yml']
                with self.assertRaisesRegex(SystemExit, 'matching paths'):
                    invoke('--approve', digest)
                self.stack['AdditionalFiles'] = original
                invoke('--approve', digest)
                self.assertEqual(cli['remote_env'](self.stack), {'A': 'updated', 'EXTRA': 'keep'})
                self.assertEqual(self.writes[-1], ('PUT', '/api/stacks/9/git/redeploy?endpointId=3'))

    def test_end_to_end(self):
        self.publish()
        self.env.unlink()
        self.enc.write_text('uncommitted')
        plan = self.invoke()
        self.assertEqual(plan['change'], ['A'])
        self.assertEqual(plan['add'], ['C'])
        self.invoke(plan['digest'])
        self.assertEqual(cli['remote_env'](self.stack),
                         dict(A='secret value', B='original', C='x=y', D='original'))
        self.invoke(self.invoke()['digest'])
        self.assertEqual(len(self.writes), 1)

    def check_sync(self, code, *args):
        with patch.object(sys, 'argv', ['csk', 'check-sync', *args]), \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as self.err:
            try:
                cli['main']()
                self.assertEqual(code, 0)
            except SystemExit as stop:
                self.assertEqual(1 if isinstance(stop.code, str) else stop.code, code)
        self.assertNotIn('original', out.getvalue())
        self.assertNotIn('secret value', out.getvalue())
        self.assertFalse(self.writes)
        return out.getvalue()

    def test_check_sync(self):
        self.publish()
        out = self.check_sync(2, 'staging')
        self.assertIn('✖ demo-staging (last changed in Git: ', out)
        self.assertIn('Different values: A\n', out)
        self.assertIn('Only in Git: C\n', out)
        self.assertIn('Only in Portainer: B\n', out)
        self.assertIn('Only in Portainer, and unused: D\n', out)
        self.assertIn('scripts/csk portainer plan staging demo-staging\n', out)

        # Only what applies is explained.
        self.stack['Env'] = [dict(name=k, value=v) for k, v in dict(A='secret value', C='x=y', D='original').items()]
        out = self.check_sync(2, 'staging', 'demo')
        self.assertNotIn('portainer plan', out)
        self.assertNotIn('decide which side', out)
        self.assertIn('remove the variable', out)

        # An empty value is the same as none.
        self.stack['Env'][2]['value'] = ''
        self.assertIn('✓ demo-staging\n', self.check_sync(0, 'staging'))

    def test_check_sync_goes_on_when_a_stack_cannot_be_compared(self):
        self.publish()
        out = self.check_sync(1)
        self.assertIn('✖ demo: secrets/production/demo.enc.env is missing', out)
        self.assertIn('Different values: A\n', out)
        self.stack['Name'] = 'other'
        self.assertIn('found 0', self.check_sync(1, 'staging'))

    def test_check_sync_warns_about_an_old_checkout(self):
        self.publish()
        self.git('init', '-q', '--bare', 'remote.git')
        self.git('remote', 'add', 'origin', str(self.root / 'remote.git'))
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/main')
        self.check_sync(2, 'staging')
        self.assertEqual(self.err.getvalue(), '')
        self.env.write_text('A=changed\n')
        self.publish()
        self.check_sync(2, 'staging')
        self.assertIn('may not be the latest main', self.err.getvalue())

    def test_stale(self):
        self.publish()
        plan = self.invoke()
        self.env.write_text('A=changed\n')
        self.publish()
        with self.assertRaises(SystemExit):
            self.invoke(approval=plan['digest'])
        flags = ['--local']
        plan = self.invoke(flags=flags)
        self.stack['Env'][0]['value'] = 'drift'
        with self.assertRaises(SystemExit):
            self.invoke(plan['digest'], flags)
        self.assertFalse(self.writes)

    def test_wrong_paths_and_invalid_files(self):
        self.stack['AdditionalFiles'] = ['production/demo/compose.yml']
        with self.assertRaises(SystemExit):
            self.invoke(flags=['--local'])
        for text in ('A=a\nA=b', 'X=y', 'A="unterminated', 'export A=x'):
            self.env.write_text(text)
            with self.assertRaises(SystemExit):
                self.secrets("encrypt")
        self.assertFalse(self.writes)

    def test_round_trip(self):
        original = self.env.read_bytes()
        self.publish()
        raw = self.enc.read_bytes()
        self.assertNotIn(b'secret value', raw)
        self.secrets('encrypt')
        self.assertEqual(self.enc.read_bytes(), raw)
        self.secrets('diff')
        self.assertFalse(self.output)
        self.env.unlink()
        os.environ['SOPS_AGE_KEY_FILE'] = str(self.keys[1])
        self.secrets('decrypt', 'demo')
        self.assertEqual(self.env.read_bytes(), original)
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        self.configure(self.keys[1:])
        self.secrets('encrypt')
        self.assertNotEqual(self.enc.read_bytes(), raw)
        os.environ['SOPS_AGE_KEY_FILE'] = str(self.keys[0])
        with self.assertRaises(SystemExit):
            self.secrets('decrypt')

    def test_verify_recovered_values_before_generation(self):
        self.publish()
        self.secrets('verify')
        self.assertIn('match committed', self.output)
        self.env.write_text('A="secret value"\nB=\nC=x=y\nNEW=local\n')
        self.secrets('verify')
        self.env.write_text('A="different"\nB=\nC=x=y\n')
        with self.assertRaisesRegex(SystemExit, 'changed: A'):
            self.secrets('verify')
        self.env.write_text('B=\nC=x=y\n')
        with self.assertRaisesRegex(SystemExit, 'missing: A'):
            self.secrets('verify')
        self.env.unlink()
        with self.assertRaisesRegex(SystemExit, 'secrets decrypt staging'):
            self.secrets('verify')

    def test_diff_and_overwrite(self):
        self.publish()
        self.env.write_text('# local guidance\n\nC=x=y\nA="secret value"\nB=\n')
        self.secrets('decrypt')
        self.assertTrue(self.env.read_text().startswith('# local guidance'))
        self.env.write_text('A=new\nD=secret value\n')
        with self.assertRaises(SystemExit) as err:
            self.secrets('diff')
        self.assertEqual(err.exception.code, 2)
        self.assertEqual(json.loads(self.output.split(' ', 1)[1]),
                         dict(added=['D'], removed=['B', 'C'], changed=['A']))
        with self.assertRaises(SystemExit):
            self.secrets('decrypt')
        with patch('builtins.input', return_value='no'), self.assertRaises(SystemExit):
            self.secrets('decrypt', '--overwrite')
        self.assertIn('A=new', self.env.read_text())
        with patch('builtins.input', return_value='yes'):
            self.secrets('decrypt', '--overwrite')
        self.secrets('diff')
        self.env.write_text('invalid local file\n')
        with patch('builtins.input', return_value='yes'):
            self.secrets('decrypt', '--overwrite')
        self.secrets('diff')

    def test_fail_closed(self):
        with self.assertRaises(SystemExit):
            self.secrets('decrypt')
        self.publish()
        before = self.enc.read_bytes()
        self.env.write_text('A=changed')
        for key in ('missing', 'bad'):
            os.environ['SOPS_AGE_KEY_FILE'] = str(self.root / key)
            with self.assertRaises(SystemExit):
                self.secrets('encrypt')
            self.assertEqual(before, self.enc.read_bytes())
            (self.root / 'bad').write_text('invalid')
        self.enc.write_text('A=plain')
        with self.assertRaises(SystemExit):
            self.secrets('decrypt')

    def test_decrypt_skips_a_stack_without_ciphertext(self):
        def decrypt(*stack):
            with patch.object(sys, 'argv', ['csk', 'secrets', 'decrypt', *stack]), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                cli['main']()
            return out.getvalue()

        self.publish()
        self.env.unlink()
        # Staging has ciphertext, production's stack is new.
        self.assertIn('not encrypted yet: secrets/production/demo.enc.env', decrypt())
        self.assertTrue(self.env.exists())
        with self.assertRaisesRegex(SystemExit, 'Missing demo.enc.env'):
            decrypt('production', 'demo')
        self.enc.unlink()
        with self.assertRaisesRegex(SystemExit, 'Missing demo.enc.env'):
            decrypt()

    def test_environments(self):
        self.publish()
        prod = self.env.with_name('demo.env')
        prod.write_text('A=production\n')
        with patch.object(sys, 'argv', ['csk', 'secrets', 'encrypt']):
            cli['main']()
        self.assertTrue((self.root / 'secrets/production/demo.enc.env').exists())
        self.secrets('diff')
        self.assertFalse(self.output)

    def test_batch_failure_keeps_previous_files(self):
        prod = self.env.with_name('demo.env')
        prod.write_text('A=initial')
        with patch.object(sys, 'argv', ['csk', 'secrets', 'encrypt']), contextlib.redirect_stdout(io.StringIO()):
            cli['main']()
            path = self.root / 'secrets/production/demo.enc.env'
            original = path.read_bytes()
            prod.write_text('A=next')
            self.env.write_text('INVALID=secret value')
            with self.assertRaises(SystemExit):
                cli['main']()
            self.assertEqual(original, path.read_bytes())

    def test_index(self):
        self.publish()
        def scan():
            return subprocess.run([sys.executable, Path(__file__).resolve().parents[1] / 'secrets/check-secrets.py'],
                                  cwd=self.root, capture_output=True).returncode
        self.assertEqual(scan(), 0)
        self.configure(self.keys[:1])
        self.git('add', '.sops.yaml')
        self.assertNotEqual(scan(), 0)
        self.git('restore', '--staged', '.sops.yaml')
        self.enc.write_bytes(self.enc.read_bytes() + b'X=plain\n')
        self.git('add', 'secrets')
        self.assertNotEqual(scan(), 0)
        self.git('restore', '--staged', 'secrets')
        self.git('add', '-f', 'key0')
        self.assertNotEqual(scan(), 0)
        self.git('restore', '--staged', 'key0')
        self.git('add', '-f', '.secrets')
        self.assertNotEqual(scan(), 0)


if __name__ == '__main__':
    unittest.main()
