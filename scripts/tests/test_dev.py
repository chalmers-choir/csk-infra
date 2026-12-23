"""Exercise the bootstrap in a disposable Git repo with a synthetic age identity."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/dev'))
from dev_images import APPS, images, pin, verify_branch  # noqa: E402


class SharedDev(unittest.TestCase):
    def test_job_gate(self):
        wait = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['wait_for_job']
        found = [{'Id': 'abc'}]
        api = Mock(side_effect=[[], found, {'State': {'Status': 'running'}},
                                found, {'State': {'Status': 'exited', 'ExitCode': 0}}])
        with patch('time.sleep') as sleep:
            wait(api, '/docker', 'postgres-dev', 'provision')
            self.assertEqual(sleep.call_count, 2)
        filters = parse_qs(urlsplit(api.call_args_list[0].args[0]).query)
        self.assertEqual(json.loads(filters['filters'][0])['label'],
                         ['com.docker.compose.project=postgres-dev', 'com.docker.compose.service=provision'])
        api = Mock(side_effect=[found, {'State': {'Status': 'exited', 'ExitCode': 1}}])
        with self.assertRaisesRegex(SystemExit, 'setup exited 1'):
            wait(api, '/docker', 'storage-dev', 'setup')
        with self.assertRaisesRegex(SystemExit, 'Timed out'):
            wait(api, '/docker', 'storage-dev', 'setup', timeout=0)

    def test_health_requires_both_versions(self):
        workflow = (ROOT / '.github/workflows/deploy-dev.yml').read_text()
        step = textwrap.dedent(workflow.split('run: |')[-1])
        mock = """
        sleep() { :; }
        curl() {
          case "$*" in
            */api/health) echo '{"status":"ok","version":"new"}' ;;
            */build-version.txt) echo "$MARKER" ;;
            *) echo 200 ;;
          esac
        }
        """
        for marker in ['old', '', 'new']:
            result = subprocess.run(['bash', '-c', mock + step.replace('{1..72}', '{1..1}')],
                                    capture_output=True, env=dict(os.environ, VERSION='new', HOST='test.invalid',
                                                                  MARKER=marker, GITHUB_STEP_SUMMARY=os.devnull,
                                                                  GITHUB_OUTPUT=os.devnull))
            self.assertEqual(result.returncode == 0, marker == 'new', result.stderr)

    def test_layouts(self):
        for app in APPS.values():
            tag = 'dev-' + 'a' * 40 + '-123-1'
            refs = [f"ghcr.io/chalmers-choir/{image}:{tag}@sha256:" + 'b' * 64 for image in app.images]
            template = (ROOT / app.pins).read_text()
            current, actual = pin(app, template, refs)
            self.assertEqual(actual, tag)
            verify_branch(app, template, current)
            self.assertEqual(current.count(refs[0]), 2)
            released = images(app, (ROOT / f'production/{app.name}/compose.yml').read_text())
            current, actual = pin(app, template, released, reset='123')
            self.assertEqual(current.count('RESET_REQUEST: "123"'), 1)
            self.assertNotEqual(actual, tag)
            verify_branch(app, template, current)
            with self.assertRaises(SystemExit):
                pin(app, template, [ref.replace(tag, 'latest') for ref in refs])
            with self.assertRaises(SystemExit):
                pin(app, template, [refs[0].replace(app.name, 'other'), *refs[1:]])
            with self.assertRaises(SystemExit):
                pin(app, template, refs + [refs[0]])

    def test_additive_upgrade(self):
        update = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['shared_update']
        old = dict(Env=[dict(name='DATABASES', value='hub,old'), dict(name='EXTRA', value='keep')])
        data = dict(stackFileContent='db', env=[dict(name='DATABASES', value='hub,old next,new')])
        result = update('postgres-dev', old, data)
        self.assertIn(dict(name='EXTRA', value='keep'), result['env'])
        self.assertIsNone(update('postgres-dev', dict(Env=result['env']), data))
        data['env'][0]['value'] = 'hub,changed next,new'
        with self.assertRaises(SystemExit):
            update('postgres-dev', old, data)

    def test_bucket_origin_upgrade(self):
        update = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['shared_update']

        def payload(entry):
            return dict(stackFileContent='new routes', env=[dict(name='STORAGE_BUCKETS', value=entry)])

        for name, app in APPS.items():
            with self.subTest(app=name):
                entry = f'{name},key,secret'
                old = dict(Env=payload(entry)['env'])
                origin = 'https://' + app.host
                desired = payload(entry + ',' + origin)
                self.assertEqual(update('storage-dev', old, desired), desired)
                self.assertIsNone(update('storage-dev', dict(Env=desired['env']), desired))
                for bad in (f'{name},new,secret,{origin}', entry + ',https://other.example',
                            entry + ',' + origin + ',https://other.example'):
                    with self.assertRaises(SystemExit):
                        update('storage-dev', old, payload(bad))

    def test_token_status(self):
        check = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['token_status']
        for result, message in [({'CSK_INFRA_TOKEN'}, 'already configured'), (set(), 'not listed'),
                                (None, 'cannot check')]:
            with patch.dict(check.__globals__, secret_names=lambda repo: result), patch('builtins.print') as log:
                check('utantill')
                self.assertIn(message, log.call_args.args[0])

    def test_update(self):
        version = 'dev-' + 'a' * 40 + '-123-1'
        builds = {target.upper() + '_IMAGE':
                  f"ghcr.io/chalmers-choir/csk-hub-{target}:{version}@sha256:" + 'b' * 64
                  for target in ('api', 'web')}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()

            git('init', '-q', '-b', 'main')
            for path in ['base/csk-hub/compose.yml', 'dev/csk-hub/compose.yml', 'production/csk-hub/compose.yml']:
                (root / path).parent.mkdir(parents=True)
                shutil.copy(ROOT / path, root / path)
            git('add', '.')
            git('-c', 'user.name=test', '-c', 'user.email=test@example.com', 'commit', '-qm', 'initial')
            git('branch', 'dev')
            git('remote', 'add', 'origin', str(root))
            env = dict(os.environ, GITHUB_RUN_ATTEMPT='1', **builds)
            script = ['python3', ROOT / 'scripts/dev/pin-dev.py']
            subprocess.run(script, cwd=root, env=env, check=True)
            self.assertEqual(git('diff', '--name-only', 'main', 'dev', '--'), 'dev/csk-hub/compose.yml')
            pins = git('show', 'dev:dev/csk-hub/compose.yml')
            self.assertEqual(pins.count(builds['API_IMAGE']), 2)
            self.assertEqual(pins.count(builds['WEB_IMAGE']), 1)
            head = git('rev-parse', 'refs/heads/dev')
            retry = dict(env, GITHUB_RUN_ATTEMPT='2')
            subprocess.run(script, cwd=root, env=retry, check=True)
            self.assertEqual(head, git('rev-parse', 'refs/heads/dev'))
            ensure = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['ensure_branch']
            original = subprocess.check_output
            with patch.dict(ensure.__globals__, URL=str(root)), patch.object(
                    subprocess, 'check_output', side_effect=lambda *a, **kw: original(*a, **kw, cwd=root)):
                self.assertEqual(ensure(['csk-hub']), head)
            template = (root / 'dev/csk-hub/compose.yml').read_text().strip()
            verify_branch(APPS['csk-hub'], template, template)
            with self.assertRaises(SystemExit):
                verify_branch(APPS['csk-hub'], template, pins.replace('-123-', '-321-', 2))
            with self.assertRaises(SystemExit):
                verify_branch(APPS['csk-hub'], template, pins.replace('512m', '513m'))
            env['WEB_IMAGE'] = builds['WEB_IMAGE'].replace('-123-', '-321-')
            self.assertNotEqual(subprocess.run(script, cwd=root, env=env).returncode, 0)
            self.assertEqual(head, git('rev-parse', 'refs/heads/dev'))

            env['API_IMAGE'] = builds['API_IMAGE'].replace('-123-', '-321-')
            subprocess.run(script, cwd=root, env=env, check=True)
            newer = git('rev-parse', 'refs/heads/dev')
            self.assertNotEqual(head, newer)
            self.assertNotEqual(subprocess.run(script, cwd=root, env=retry).returncode, 0)
            self.assertEqual(newer, git('rev-parse', 'refs/heads/dev'))
            # A fresh dispatch with the earlier pair is an intentional rollback.
            subprocess.run(script, cwd=root, env=dict(env, **builds), check=True)
            self.assertEqual(pins, git('show', 'dev:dev/csk-hub/compose.yml'))
            # Without images, dev gets the release in production.
            subprocess.run(script, cwd=root, env=dict(env, API_IMAGE='', WEB_IMAGE=''), check=True)
            released = images(APPS['csk-hub'], (root / 'production/csk-hub/compose.yml').read_text())
            self.assertEqual(images(APPS['csk-hub'], git('show', 'dev:dev/csk-hub/compose.yml')), released)
            subprocess.run(script, cwd=root, env=dict(env, **builds), check=True)

            # Upgrade a Hub-only dev branch, preserving the live Hub preview.
            for app in APPS.values():
                if app.name != 'csk-hub':
                    for path in (app.base, app.pins):
                        (root / path).parent.mkdir(parents=True)
                        shutil.copy(ROOT / path, root / path)
            git('config', 'user.name', 'test')
            git('config', 'user.email', 'test@example.com')
            git('add', '.')
            git('commit', '-qm', 'Add the remaining apps')
            with patch.dict(ensure.__globals__, URL=str(root)), patch.object(
                    subprocess, 'check_output', side_effect=lambda *a, **kw: original(*a, **kw, cwd=root)), \
                    patch('builtins.input', return_value='yes'):
                upgraded = ensure(APPS)
                self.assertEqual(ensure(APPS), upgraded)
            for app in APPS.values():
                if app.name == 'csk-hub':
                    continue
                refs = [f'ghcr.io/chalmers-choir/{name}:{version}@sha256:' + 'c'*64 for name in app.images]
                app_env = dict(env, APP=app.name, API_IMAGE=refs[0], WEB_IMAGE=refs[1] if app.split else '')
                subprocess.run(script, cwd=root, env=app_env, check=True)
                self.assertEqual(git('diff', '--name-only', 'dev^', 'refs/heads/dev', '--'), app.pins)
                self.assertEqual(git('show', f'dev:{app.pins}').count(refs[0]), 2)
                self.assertEqual(pins, git('show', 'dev:dev/csk-hub/compose.yml'))

    def test_bootstrap(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for directory in ('scripts', 'base', 'infrastructure', 'dev', 'staging'):
                shutil.copytree(ROOT / directory, root / directory)
            shutil.copy(ROOT / '.gitignore', root)
            key = root / 'test.agekey'
            subprocess.run(['age-keygen', '-o', key], check=True, capture_output=True)
            config = json.loads((ROOT / '.sops.yaml').read_text())
            config['creation_rules'][0]['age'] = subprocess.check_output(
                ['age-keygen', '-y', key], text=True).strip()
            (root / '.sops.yaml').write_text(json.dumps(config))
            with patch.dict(os.environ, SOPS_AGE_KEY_FILE=str(key), GIT_AUTHOR_NAME='Test',
                            GIT_AUTHOR_EMAIL='test@example.com', GIT_COMMITTER_NAME='Test',
                            GIT_COMMITTER_EMAIL='test@example.com'):
                def run(*args, **kwargs):
                    return subprocess.run(args, cwd=root, check=True, stdout=subprocess.PIPE, **kwargs).stdout

                run('git', 'init', '-q')
                run('git', 'add', '.')
                run('git', 'commit', '-qm', 'fixtures')
                run('scripts/setup/wizard-portainer-stack.sh', '--dev-secrets', input=b'yes\nyes\n')
                self.assertEqual(len(list((root / 'secrets/dev').glob('*.enc.env'))), 7)
                run('scripts/secrets/generate-secrets.py', '--dev')
                run('scripts/csk', 'secrets', 'diff', 'dev')
                # Hub's demo data gets the clients that the other apps already have.
                utantill = root / '.secrets/utantill-dev.env'
                utantill.write_text(utantill.read_text().replace('CLIENT_ID=', 'CLIENT_ID=the-id')
                                    .replace('CLIENT_SECRET=', 'CLIENT_SECRET=the-secret'))
                run('scripts/csk', 'secrets', 'encrypt', 'dev')
                run('git', 'add', 'secrets')
                run('git', 'commit', '-qm', 'Add a client')
                run('scripts/secrets/generate-secrets.py', '--dev')
                hub = (root / '.secrets/csk-hub-dev.env').read_text()
                self.assertRegex(hub, r'(?m)^DEMO_PASSWORD=[0-9a-f]{16}$')
                self.assertIn('\nDEMO_SIGN_IN_CLIENTS=utantill,https://dev-utantill.chalmerssangkor.se,the-id,the-secret\n', hub)
                run('scripts/csk', 'secrets', 'encrypt', 'dev')
                run('git', 'add', 'secrets')
                run('git', 'commit', '-qm', 'Update the demo data settings')
                dev = runpy.run_path(str(root / 'scripts/dev/provision-dev.py'))
                stacks = dev['prepare']('172.16.0.0/16', APPS)
                self.assertEqual(set(stacks), {'postgres-dev', 'storage-dev'} | {key + '-dev' for key in APPS})
                for name, payload in stacks.items():
                    values = {v['name']: v['value'] for v in payload['env']}
                    content = payload.get('stackFileContent')
                    if 'RepositoryURL' in payload:
                        self.assertEqual(payload['RepositoryReferenceName'], 'refs/heads/dev')
                        self.assertNotIn('stackFileContent', payload)
                        content = dev['render']([payload['ComposeFile'], *payload['AdditionalFiles']],
                                                dev['csk'].committed)
                    model = json.loads(run('docker', 'compose', '-p', name, '-f', '-', 'config',
                                           '--format', 'json', input=content.encode(),
                                           env={**os.environ, **values}))
                    services = model['services']
                    if name == 'storage-dev':
                        self.assertIn('traefik_proxy', model['networks'])
                        labels = services['garage']['labels']
                        host = 'Host(`dev-s3.chalmerssangkor.se`)'
                        self.assertEqual(labels['traefik.http.routers.storage-dev.rule'], host)
                        router = 'traefik.http.routers.storage-dev-uploads.'
                        self.assertEqual(labels[router + 'rule'], host + ' && (Method(`PUT`) || Method(`POST`))')
                        self.assertEqual(labels[router + 'middlewares'], 'storage-dev-uploads')
                        self.assertEqual(labels['traefik.http.middlewares.storage-dev-uploads.buffering.maxRequestBodyBytes'],
                                         '100000000')
                        origins = {parts[0]: parts[3:] for parts in
                                   (entry.split(',') for entry in values['STORAGE_BUCKETS'].split())}
                        self.assertEqual(origins, {key: ['https://' + app.host] for key, app in APPS.items()})
                        self.assertIn('csk-dev-garage', services['garage']['networks']['database']['aliases'])
                    if 'RepositoryURL' in payload:
                        endpoints = [service['environment']['S3_ENDPOINT'] for service in services.values()
                                     if 'S3_ENDPOINT' in service.get('environment', {})]
                        # Only the reset uses the address that doesn't exist outside dev's network.
                        self.assertEqual(sorted(endpoints),
                                         ['http://csk-dev-garage:3900', 'https://dev-s3.chalmerssangkor.se'])
                        self.assertEqual(services['migrate']['environment']['S3_ENDPOINT'], 'http://csk-dev-garage:3900')
                    if name == 'csk-hub-dev':
                        self.assertEqual(services['api']['image'], services['migrate']['image'])
                        self.assertIn('csk-hub-web:', services['web']['image'])
                        self.assertEqual(values['TRUSTED_PROXIES'], '172.16.0.0/16')
                writes = []
                created = {}

                def api(path, method='GET', body=None):
                    if method == 'POST':
                        writes.append(path)
                        if 'stackFileContent' in body:
                            created[f'/stacks/{len(writes)}'] = dict(Name=body['name'], Env=body['env'],
                                                                   Type=2, EndpointId=1)
                        if 'RepositoryURL' in body:
                            self.assertIn('/repository?', path)
                            created[f'/stacks/{len(writes)}'] = dict(
                                Name=body['name'], Env=body['env'], Type=2, EndpointId=1,
                                GitConfig=dict(URL=body['RepositoryURL'], ReferenceName=body['RepositoryReferenceName'],
                                               ConfigHash='revision'), EntryPoint=body['ComposeFile'],
                                AdditionalFiles=body['AdditionalFiles'], AutoUpdate=body['AutoUpdate'])
                        return {'Id': len(writes)}
                    if '/containers/json?' in path:
                        return [{'Id': 'fixture'}]
                    if path.endswith('/containers/fixture/json'):
                        return {'State': {'Status': 'exited', 'ExitCode': 0}}
                    if path in created:
                        return created[path]
                    return {} if path.endswith('/volumes') else []

                with patch('builtins.input', return_value='yes'):
                    with patch.dict(dev['provision'].__globals__, wait_for_job=Mock(side_effect=SystemExit('failed'))):
                        with self.assertRaisesRegex(SystemExit, 'failed'):
                            dev['provision'](api, 1, stacks, 'revision')
                        self.assertFalse(any('/repository?' in path for path in writes))
                    writes.clear()
                    hook = dev['provision'](api, 1, stacks, 'revision')
                    self.assertEqual(hook, {a: stacks[a + '-dev']['AutoUpdate']['Webhook'] for a in APPS})
                self.assertEqual(len(writes), 9)
                # Existing GitOps stacks keep their own webhook and environment.
                def rerun(path, **kwargs):
                    if path == '/stacks':
                        return [dict(item, Id=int(key.split('/')[-1])) for key, item in created.items()]
                    if path.endswith('/networks'):
                        return [dict(Name=dev['NETWORK'], Internal=True, Driver='bridge')]
                    if path.endswith('/volumes'):
                        return dict(Volumes=[dict(Name=dev['VOLUME'], Driver='local')])
                    return api(path, **kwargs)
                with patch('builtins.input', return_value='yes'):
                    self.assertEqual(hook, dev['provision'](rerun, 1, stacks, 'revision'))
                self.assertEqual(len(writes), 9)


if __name__ == '__main__':
    unittest.main()
