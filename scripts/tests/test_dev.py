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
        data = dict(env=[dict(name='DATABASES', value='hub,old next,new')])
        result = update('postgres-dev', old, data)
        self.assertIn(dict(name='EXTRA', value='keep'), result['Env'])
        self.assertIsNone(update('postgres-dev', dict(Env=result['Env']), data))
        data['env'][0]['value'] = 'hub,changed next,new'
        with self.assertRaises(SystemExit):
            update('postgres-dev', old, data)

    def test_bucket_origin_retirement(self):
        update = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))['shared_update']

        def payload(entry):
            return dict(env=[dict(name='STORAGE_BUCKETS', value=entry)])

        for name, app in APPS.items():
            with self.subTest(app=name):
                entry = f'{name},key,secret'
                origin = 'https://' + app.host
                old = dict(Env=payload(entry + ',' + origin)['env'])
                desired = payload(entry)
                self.assertEqual(update('storage-dev', old, desired),
                                 dict(RepositoryReferenceName='refs/heads/main', Env=desired['env']))
                self.assertIsNone(update('storage-dev', dict(Env=desired['env']), desired))
                for bad in (f'{name},new,secret', entry + ',https://other.example',
                            entry + ',' + origin + ',https://other.example'):
                    with self.assertRaises(SystemExit):
                        update('storage-dev', old, payload(bad))

    def test_cookie_secret_is_unique_and_separate(self):
        tools = runpy.run_path(str(ROOT / 'scripts/secrets/generate-secrets.py'))
        check = tools['check_cookie']
        seen = set()
        for i, (app, (cookie_field, oidc_field)) in enumerate(tools['COOKIE_KEYS'].items()):
            value = str(i) * 48
            settings = {cookie_field: value, oidc_field: 'oidc-secret'}
            check('dev', app, settings, seen)
            with self.assertRaises(SystemExit):
                check('staging', app, settings, seen)
            for bad in ({cookie_field: 'short'}, {cookie_field: value, oidc_field: value},
                        {cookie_field: value, 'KLOKKYLEN_HUB_TOKEN_KEY': value}):
                with self.assertRaises(SystemExit):
                    check('dev', app, bad, set())

    def test_diagnostics_client_not_a_demo_login_client(self):
        environment = runpy.run_path(str(ROOT / 'scripts/secrets/generate-secrets.py'))['Environment']
        fixture = environment.__new__(environment)
        fixture.read = lambda app: {
            'klokkylen': {
                'PUBLIC_HOST': 'dev-klokkylen.chalmerssangkor.se',
                'KLOKKYLEN_HUB_CLIENT_ID': 'login-id',
                'KLOKKYLEN_HUB_CLIENT_SECRET': 'login-secret',
                'DIAGNOSTICS_CLIENT_ID': 'machine-id',
            },
            'utantill': {'DIAGNOSTICS_CLIENT_ID': 'unrelated-id'},
        }.get(app, {})
        self.assertEqual(fixture.sign_in_clients(), 'klokkylen,https://dev-klokkylen.chalmerssangkor.se,login-id,login-secret')

    def test_storage_setup_removes_legacy_cors(self):
        source = (ROOT / 'infrastructure/storage/compose.yml').read_text()
        setup = textwrap.dedent(source.split('  setup:\n    content: |\n')[1].split('\nnetworks:')[0]).replace('$$', '$')
        mock = """
        import assert from "node:assert/strict";
        const key = "GK" + "a".repeat(24);
        const temporary = "GK" + "b".repeat(24);
        const secret = "c".repeat(64);
        process.env.GARAGE_ADMIN = "http://admin.invalid";
        process.env.GARAGE_S3 = "http://s3.invalid";
        process.env.GARAGE_ADMIN_TOKEN = "test";
        process.env.STORAGE_BUCKETS = "test-bucket," + key + "," + secret + ",https://old.invalid";
        const calls = [];
        globalThis.fetch = async (raw, options) => {
          const url = new URL(raw);
          const path = url.pathname.split("/").at(-1);
          const body = options.body ? JSON.parse(options.body) : undefined;
          calls.push([path, options.method, body]);
          const json = (data) => new Response(JSON.stringify(data));
          if (url.host === "s3.invalid") {
            assert.equal(options.method, "DELETE");
            assert.equal(url.search, "?cors=");
            assert.match(options.headers.authorization, new RegExp(temporary));
            return new Response(null, {status: 204});
          }
          if (path === "GetClusterStatus") return json({nodes: [{role: {}}]});
          if (path === "ListBuckets") return json([{id: "id", globalAliases: ["test-bucket"]}]);
          if (path === "ListKeys") return json([{id: key}]);
          if (path === "CreateKey") return json({accessKeyId: temporary, secretAccessKey: secret});
          if (path === "AllowBucketKey" || path === "DeleteKey") return json({});
          throw Error("Unexpected call: " + path);
        };
        """
        verify = """
        assert.deepEqual(calls.filter(([path]) => path === "AllowBucketKey").map((x) => x[2]), [
          {bucketId: "id", accessKeyId: key, permissions: {read: true, write: true, owner: false}},
          {bucketId: "id", accessKeyId: temporary, permissions: {read: false, write: false, owner: true}},
        ]);
        assert.equal(calls.at(-1)[0], "DeleteKey");
        assert.equal(calls.filter(([path]) => path === "test-bucket").length, 1);
        """
        result = subprocess.run(['node', '--input-type=module'], input=mock + setup + verify,
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shared_git_layout_and_conflict(self):
        dev = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))
        for name, extra in [('postgres-dev', []), ('storage-dev', ['dev/storage/compose.yml'])]:
            entry = f'infrastructure/{name.removesuffix("-dev")}/compose.yml'
            self.assertEqual(dev['csk'].stack_git_layout('dev', Path(entry).parent), ('main', entry, extra))
            payload = dict(name=name, ComposeFile=entry, AdditionalFiles=extra)
            with self.assertRaisesRegex(SystemExit, 'still a pasted stack'):
                dev['verify_shared'](dict(GitConfig=None), payload)
            stack = dict(GitConfig=dict(URL=dev['URL'], ReferenceName='refs/heads/main'),
                         EntryPoint=entry, AdditionalFiles=extra, AutoUpdate=dict(Interval='5m'))
            for interval in ('1m', '1m0s', '5m', '5m0s'):
                dev['verify_shared'](dict(stack, AutoUpdate=dict(Interval=interval)), payload)
            for wrong in [dict(EntryPoint='other.yml'), dict(AdditionalFiles=['wrong.yml']),
                          dict(AutoUpdate=dict(Webhook='wrong')), dict(AutoUpdate=dict(Interval='10m')),
                          dict(GitConfig=dict(URL=dev['URL'], ReferenceName='refs/heads/dev'))]:
                with self.assertRaises(SystemExit):
                    dev['verify_shared'](dict(stack, **wrong), payload)

    def test_shared_git_redeploy_preserves_existing_values(self):
        dev = runpy.run_path(str(ROOT / 'scripts/dev/provision-dev.py'))
        payload = dict(name='postgres-dev', ComposeFile='infrastructure/postgres/compose.yml',
                       AdditionalFiles=[], env=[dict(name='DATABASES', value='hub,old next,new')])
        current = dict(Name='postgres-dev', Id=9, EndpointId=1, Type=2, Status=1,
                       GitConfig=dict(URL=dev['URL'], ReferenceName='refs/heads/main'),
                       EntryPoint=payload['ComposeFile'], AdditionalFiles=[],
                       AutoUpdate=dict(Interval='5m'),
                       Env=[dict(name='DATABASES', value='hub,old'), dict(name='EXTRA', value='keep')])
        writes = []

        def api(path, method='GET', body=None):
            if method == 'PUT':
                self.assertEqual(path, '/stacks/9/git/redeploy?endpointId=1')
                self.assertEqual(body['RepositoryReferenceName'], 'refs/heads/main')
                self.assertNotIn('StackFileContent', body)
                writes.append(path)
                current['Env'] = body['Env']
            if path == '/stacks':
                return [current]
            if path == '/stacks/9' or method == 'PUT':
                return current
            if path.endswith('/networks'):
                return [dict(Name=dev['NETWORK'], Internal=True, Driver='bridge')]
            if path.endswith('/volumes'):
                return dict(Volumes=[dict(Name=dev['VOLUME'], Driver='local')])
            self.fail('Unexpected request: ' + path)

        with patch('builtins.input', return_value='yes'), patch.dict(
                dev['provision'].__globals__, wait_for_job=Mock()) as state:
            dev['provision'](api, 1, {'postgres-dev': payload}, 'dev-revision', 'main-revision')
            state['wait_for_job'].assert_called_once_with(api, '/endpoints/1/docker', 'postgres-dev', 'provision')
            self.assertEqual(dev['csk'].remote_env(current), dict(DATABASES='hub,old next,new', EXTRA='keep'))
            dev['provision'](api, 1, {'postgres-dev': payload}, 'dev-revision', 'main-revision')
            self.assertEqual(len(writes), 1)

        current['GitConfig'] = None
        with self.assertRaisesRegex(SystemExit, 'still a pasted stack'):
            dev['provision'](api, 1, {'postgres-dev': payload}, 'dev-revision', 'main-revision')
        self.assertEqual(len(writes), 1)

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
                klokkylen = root / '.secrets/klokkylen-dev.env'
                klokkylen.write_text(klokkylen.read_text().replace('KLOKKYLEN_HUB_CLIENT_ID=', 'KLOKKYLEN_HUB_CLIENT_ID=login-id')
                                     .replace('KLOKKYLEN_HUB_CLIENT_SECRET=', 'KLOKKYLEN_HUB_CLIENT_SECRET=login-secret')
                                     .replace('DIAGNOSTICS_CLIENT_ID=', 'DIAGNOSTICS_CLIENT_ID=machine-id'))
                run('scripts/csk', 'secrets', 'encrypt', 'dev')
                run('git', 'add', 'secrets')
                run('git', 'commit', '-qm', 'Add clients')
                run('scripts/secrets/generate-secrets.py', '--dev')
                hub = (root / '.secrets/csk-hub-dev.env').read_text()
                self.assertRegex(hub, r'(?m)^DEMO_PASSWORD=[0-9a-f]{16}$')
                demo_clients = next(line.split('=', 1)[1].split() for line in hub.splitlines()
                                    if line.startswith('DEMO_SIGN_IN_CLIENTS='))
                self.assertEqual(set(demo_clients), {
                    'utantill,https://dev-utantill.chalmerssangkor.se,the-id,the-secret',
                    'klokkylen,https://dev-klokkylen.chalmerssangkor.se,login-id,login-secret',
                })
                self.assertIn('DIAGNOSTICS_CLIENT_ID=machine-id', klokkylen.read_text())
                run('scripts/csk', 'secrets', 'encrypt', 'dev')
                run('git', 'add', 'secrets')
                run('git', 'commit', '-qm', 'Update the demo data settings')
                dev = runpy.run_path(str(root / 'scripts/dev/provision-dev.py'))
                stacks = dev['prepare']('172.16.0.0/16', APPS)
                self.assertEqual(set(stacks), {'postgres-dev', 'storage-dev'} | {key + '-dev' for key in APPS})
                for name, payload in stacks.items():
                    values = {v['name']: v['value'] for v in payload['env']}
                    shared = name in ('postgres-dev', 'storage-dev')
                    self.assertEqual(payload['RepositoryReferenceName'], 'refs/heads/main' if shared else 'refs/heads/dev')
                    self.assertNotIn('stackFileContent', payload)
                    if shared:
                        self.assertEqual(payload['AutoUpdate']['Interval'], '1m')
                        self.assertNotIn('Webhook', payload['AutoUpdate'])
                        self.assertEqual(payload['ComposeFile'], f'infrastructure/{name.removesuffix("-dev")}/compose.yml')
                        self.assertEqual(payload['AdditionalFiles'], ['dev/storage/compose.yml'] if name == 'storage-dev' else [])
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
                        self.assertEqual(origins, {key: [] for key in APPS})
                        self.assertIn('csk-dev-garage', services['garage']['networks']['database']['aliases'])
                    if not shared:
                        endpoints = [service['environment']['S3_ENDPOINT'] for service in services.values()
                                     if 'S3_ENDPOINT' in service.get('environment', {})]
                        # Only the reset uses the address that doesn't exist outside dev's network.
                        self.assertEqual(sorted(endpoints),
                                         ['http://csk-dev-garage:3900', 'https://dev-s3.chalmerssangkor.se'])
                        self.assertEqual(services['migrate']['environment']['S3_ENDPOINT'], 'http://csk-dev-garage:3900')
                    if name == 'klokkylen-dev':
                        self.assertEqual(services['api']['environment']['DIAGNOSTICS_CLIENT_ID'], 'machine-id')
                        for service in ('migrate', 'web'):
                            self.assertNotIn('DIAGNOSTICS_CLIENT_ID', services[service].get('environment', {}))
                    if name == 'csk-hub-dev':
                        self.assertEqual(services['api']['image'], services['migrate']['image'])
                        self.assertIn('csk-hub-web:', services['web']['image'])
                        self.assertEqual(values['TRUSTED_PROXIES'], '172.16.0.0/16')
                writes = []
                created = {}

                def api(path, method='GET', body=None):
                    if method == 'POST':
                        writes.append(path)
                        if 'RepositoryURL' in body:
                            self.assertIn('/repository?', path)
                            created[f'/stacks/{len(writes)}'] = dict(
                                Name=body['name'], Env=body['env'], Type=2, EndpointId=1,
                                GitConfig=dict(URL=body['RepositoryURL'], ReferenceName=body['RepositoryReferenceName'],
                                               ConfigHash='main-revision' if body['RepositoryReferenceName'] == 'refs/heads/main'
                                               else 'revision'), EntryPoint=body['ComposeFile'],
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
                            dev['provision'](api, 1, stacks, 'revision', 'main-revision')
                        self.assertEqual(sum('/repository?' in path for path in writes), 2)
                        self.assertFalse(any('/string?' in path for path in writes))
                    writes.clear()
                    hook = dev['provision'](api, 1, stacks, 'revision', 'main-revision')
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
                    self.assertEqual(hook, dev['provision'](rerun, 1, stacks, 'revision', 'main-revision'))
                self.assertEqual(len(writes), 9)


if __name__ == '__main__':
    unittest.main()
