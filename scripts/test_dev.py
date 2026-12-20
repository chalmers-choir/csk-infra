"""Exercise the bootstrap in a disposable Git repo with a synthetic age identity."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class SharedDev(unittest.TestCase):
    def test_update(self):
        workflow = (ROOT / '.github/workflows/deploy-dev.yml').read_text()
        step = workflow.split('name: Update only the two Portainer image variables')[1]
        script = textwrap.dedent(step.split('run: |\n')[1].split('      - name:')[0])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            compose = (ROOT / 'dev/csk-hub/compose.yml').read_text()
            (root / 'file').write_text(json.dumps(dict(StackFileContent=compose)))
            host = 'dev-portal.chalmerssangkor.se'
            stack = dict(Name='csk-hub-dev', Type=2, Status=1, EndpointId=4, GitConfig=None,
                         Env=[dict(name='PUBLIC_HOST', value=host), dict(name='SECRET', value='keep'),
                              dict(name='DEV_API_IMAGE', value='old'), dict(name='DEV_WEB_IMAGE', value='old')])
            mock = """curl() {
              case "$*" in
                */stacks/9) cat stack ;;
                */stacks/9/file) cat file ;;
                *PUT*endpointId=4) cp update.json sent ;;
                *) exit 1 ;;
              esac
            }
            """
            def deploy():
                (root / 'stack').write_text(json.dumps(stack))
                return subprocess.run(['bash', '-c', mock + script], cwd=root,
                                      env=dict(PATH=os.environ['PATH'], RUNNER_TEMP=folder,
                                               PORTAINER_URL='https://test.invalid', STACK_ID='9',
                                               APP='csk-hub', HOST=host, PORTAINER_API_KEY='test',
                                               API_IMAGE='api', WEB_IMAGE='web')).returncode

            self.assertEqual(deploy(), 0)
            sent = root / 'sent'
            result = json.loads(sent.read_text())
            self.assertEqual(result['stackFileContent'], compose)
            self.assertEqual([v['value'] for v in result['env']], [host, 'keep', 'api', 'web'])
            sent.unlink()
            stack['Name'] = 'csk-hub'
            self.assertNotEqual(deploy(), 0)
            self.assertFalse(sent.exists())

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
                    model = json.loads(run('docker', 'compose', '-p', name, '-f', '-', 'config',
                                           '--format', 'json', input=payload['stackFileContent'].encode(),
                                           env={**os.environ, **values}))
                    services = model['services']
                    if name == 'storage-dev':
                        self.assertNotIn('traefik_proxy', model['networks'])
                        self.assertIn('csk-dev-garage', services['garage']['networks']['database']['aliases'])
                    if name == 'csk-hub-dev':
                        self.assertEqual(services['api']['image'], services['migrate']['image'])
                        self.assertEqual(services['web']['image'], values['DEV_WEB_IMAGE'])
                        self.assertEqual(values['TRUSTED_PROXIES'], '172.16.0.0/16')
                writes = []
                created = {}

                def api(path, method='GET', body=None):
                    if method == 'POST':
                        writes.append(path)
                        if 'stackFileContent' in body:
                            created[f'/stacks/{len(writes)}'] = dict(Name=body['name'], Env=body['env'],
                                                                   Type=2, EndpointId=1)
                        return {'Id': len(writes)}
                    if path in created:
                        return created[path]
                    return {} if path.endswith('/volumes') else []

                with patch('builtins.input', return_value='yes'):
                    dev['provision'](api, 1, stacks)
                self.assertEqual(len(writes), 5)


if __name__ == '__main__':
    unittest.main()
