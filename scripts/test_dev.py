"""Exercise the bootstrap in a disposable Git repo with a synthetic age identity."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class SharedDev(unittest.TestCase):
    def test_update(self):
        version = 'dev-' + 'a' * 40 + '-123-1'
        images = {target.upper() + '_IMAGE':
                  f"ghcr.io/chalmers-choir/csk-hub-{target}:{version}@sha256:" + 'b' * 64
                  for target in ('api', 'web')}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()

            git('init', '-q', '-b', 'main')
            for path in ['base/csk-hub/compose.yml', 'dev/csk-hub/compose.yml']:
                (root / path).parent.mkdir(parents=True)
                shutil.copy(ROOT / path, root / path)
            git('add', '.')
            git('-c', 'user.name=test', '-c', 'user.email=test@example.com', 'commit', '-qm', 'initial')
            git('branch', 'dev')
            git('remote', 'add', 'origin', str(root))
            env = dict(os.environ, **images)
            script = ['python3', ROOT / 'scripts/pin-dev.py']
            subprocess.run(script, cwd=root, env=env, check=True)
            self.assertEqual(git('diff', '--name-only', 'main', 'dev', '--'), 'dev/csk-hub/compose.yml')
            pins = git('show', 'dev:dev/csk-hub/compose.yml')
            self.assertEqual(pins.count(images['API_IMAGE']), 2)
            self.assertEqual(pins.count(images['WEB_IMAGE']), 1)
            head = git('rev-parse', 'refs/heads/dev')
            subprocess.run(script, cwd=root, env=env, check=True)
            self.assertEqual(head, git('rev-parse', 'refs/heads/dev'))
            ensure = runpy.run_path(str(ROOT / 'scripts/provision-dev.py'))['ensure_branch']
            original = subprocess.check_output
            with patch.dict(ensure.__globals__, URL=str(root)), patch.object(
                    subprocess, 'check_output', side_effect=lambda *a, **kw: original(*a, **kw, cwd=root)):
                self.assertEqual(ensure(), head)
            env['WEB_IMAGE'] = images['WEB_IMAGE'].replace('-123-', '-321-')
            self.assertNotEqual(subprocess.run(script, cwd=root, env=env).returncode, 0)
            self.assertEqual(head, git('rev-parse', 'refs/heads/dev'))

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
                run('scripts/wizard-portainer-stack.sh', '--dev-secrets', input=b'yes\nyes\n')
                self.assertEqual(len(list((root / 'secrets/dev').glob('*.enc.env'))), 3)
                run('scripts/generate-secrets.sh', '--dev')
                run('scripts/csk', 'secrets', 'diff', 'dev')
                dev = runpy.run_path(str(root / 'scripts/provision-dev.py'))
                stacks = dev['prepare']('172.16.0.0/16')
                self.assertEqual(set(stacks), {'postgres-dev', 'storage-dev', 'csk-hub-dev'})
                for name, payload in stacks.items():
                    values = {v['name']: v['value'] for v in payload['env']}
                    content = payload.get('stackFileContent')
                    if name == 'csk-hub-dev':
                        self.assertEqual(payload['RepositoryReferenceName'], 'refs/heads/dev')
                        self.assertNotIn('stackFileContent', payload)
                        content = dev['render']([payload['ComposeFile'], *payload['AdditionalFiles']],
                                                dev['csk'].committed)
                    model = json.loads(run('docker', 'compose', '-p', name, '-f', '-', 'config',
                                           '--format', 'json', input=content.encode(),
                                           env={**os.environ, **values}))
                    services = model['services']
                    if name == 'storage-dev':
                        self.assertNotIn('traefik_proxy', model['networks'])
                        self.assertIn('csk-dev-garage', services['garage']['networks']['database']['aliases'])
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
                    if path in created:
                        return created[path]
                    return {} if path.endswith('/volumes') else []

                with patch('builtins.input', return_value='yes'):
                    hook = dev['provision'](api, 1, stacks, 'revision')
                    self.assertEqual(hook, stacks['csk-hub-dev']['AutoUpdate']['Webhook'])
                self.assertEqual(len(writes), 5)


if __name__ == '__main__':
    unittest.main()
