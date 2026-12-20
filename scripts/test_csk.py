"""Offline integration tests. All remote calls use the fixture below."""
import base64
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

cli = runpy.run_path(str(Path(__file__).with_name('csk')))['main'].__globals__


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
        self.created = False
        self.history = []
        self.destroyed = set()
        for mock in (patch.dict(cli, ROOT=root, request=self.request),
                     patch.dict(os.environ, PORTAINER_URL='https://portainer.test',
                                PORTAINER_API_KEY='token', GOOGLE_CLOUD_PROJECT='demo-project'),
                     patch('subprocess.check_output', return_value='fake')):
            mock.start()
            self.addCleanup(mock.stop)

    def request(self, host, auth, path, method='GET', body=None, missing=False):
        if method != 'GET':
            self.writes.append((method, path))
        if host == 'portainer.test':
            self.assertEqual(auth, {'X-API-Key': 'token'})
            if method == 'PUT':
                self.assertEqual(path, '/api/stacks/9/git/redeploy?endpointId=3')
                self.stack['Env'] = body['Env']
                return {}
            return [self.stack] if path == '/api/stacks' else self.stack
        self.assertEqual(host, 'secretmanager.googleapis.com')
        self.assertEqual(auth, {'Authorization': 'Bearer fake'})
        prefix = '/v1/projects/demo-project/secrets'
        if path == prefix + '?secretId=csk-staging':
            self.created = True
            return {}
        self.assertTrue(path.startswith(prefix + '/csk-staging'))
        suffix = path[len(prefix + '/csk-staging'):]
        if not suffix:
            return {'etag': 'v'} if self.created else None
        if suffix == ':addVersion':
            self.history.append(body['payload']['data'])
            return {'name': f'v/{len(self.history)}'}
        if suffix.startswith('/versions?'):
            return {'versions': [dict(name=f'v/{n}', etag=str(n),
                                      state='DESTROYED' if n in self.destroyed else 'ENABLED')
                                 for n in range(1, len(self.history)+1)]}
        if suffix == '/versions/latest:access':
            suffix = f'/versions/{len(self.history)}:access'
        n = int(suffix.split('/')[-1].split(':')[0])
        if suffix.endswith(':destroy'):
            self.assertEqual(body, {'etag': str(n)})
            self.destroyed.add(n)
            return {}
        self.assertTrue(suffix.endswith(':access'))
        return {'name': f'v/{n}', 'payload': {'data': self.history[n-1]}}

    def invoke(self, target='google', approval=None, flags=()):
        args = ['csk', target, 'plan' if approval is None else 'apply', 'staging']
        if target == 'portainer':
            args.append('demo-staging')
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

    def publish(self):
        self.invoke(approval=self.invoke()['digest'])

    def test_end_to_end(self):
        self.publish()
        self.assertEqual(len(self.writes), 2)
        self.publish()
        self.assertEqual(len(self.writes), 2)
        self.env.unlink()
        plan = self.invoke('portainer')
        self.assertEqual(plan['change'], ['A'])
        self.assertEqual(plan['add'], ['C'])
        self.invoke('portainer', plan['digest'])
        self.assertEqual(cli['remote_env'](self.stack),
                         dict(A='secret value', B='original', C='x=y', D='original'))
        self.invoke('portainer', self.invoke('portainer')['digest'])
        self.assertEqual(len(self.writes), 3)

    def test_stale(self):
        plan = self.invoke()
        self.env.write_text('A=changed\n')
        with self.assertRaises(SystemExit):
            self.invoke(approval=plan['digest'])
        flags = ['--local']
        plan = self.invoke('portainer', flags=flags)
        self.stack['Env'][0]['value'] = 'drift'
        with self.assertRaises(SystemExit):
            self.invoke('portainer', plan['digest'], flags)
        self.assertFalse(self.writes)

    def test_wrong_paths_and_invalid_files(self):
        self.stack['AdditionalFiles'] = ['production/demo/compose.yml']
        with self.assertRaises(SystemExit):
            self.invoke('portainer', flags=['--local'])
        for text in ('A=a\nA=b', 'X=y', 'A="unterminated', 'export A=x'):
            self.env.write_text(text)
            with self.assertRaises(SystemExit):
                self.invoke()
        self.assertFalse(self.writes)

    def test_retention_and_merge(self):
        self.publish()
        for n in (2, 3):
            self.env.write_text(f'A=value{n}\nC=\n')
            self.publish()
        self.env.write_text('A=value4')
        with self.assertRaises(SystemExit):
            self.publish()
        flags = ['--prune']
        plan = self.invoke(flags=flags)
        self.assertEqual(plan['destroy'], [2, 1])
        self.invoke(approval=plan['digest'], flags=flags)
        self.assertEqual(self.destroyed, {1, 2})
        self.assertEqual(json.loads(base64.b64decode(self.history[-1]))['demo-staging']['C'], 'x=y')

    def test_remote_google_drift(self):
        self.publish()
        self.env.write_text('A=next')
        plan = self.invoke()
        self.history.append(self.history[-1])
        with self.assertRaises(SystemExit):
            self.invoke(approval=plan['digest'])
        self.assertEqual(len(self.history), 2)


if __name__ == '__main__':
    unittest.main()
