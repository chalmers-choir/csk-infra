import runpy
import unittest
from pathlib import Path

generator = runpy.run_path(str(Path(__file__).with_name('generate-secrets.py')))
check = generator['check_storage']


class Storage(unittest.TestCase):
    def test_bindings(self):
        seen = set()
        for name, prefix in [('production', ''), ('dev', 'dev-'), ('staging', 'staging-')]:
            host = prefix + 's3.chalmerssangkor.se'
            check(name, 'storage', {'S3_HOST': host}, seen)
            for app in generator['APPS']:
                compose = (generator['ROOT'] / 'base' / app / 'compose.yml').read_text()
                self.assertIn('S3_BUCKET: ' + app + '\n', compose)
                self.assertIn('S3_REGION: garage', compose)
                values = dict(S3_ENDPOINT='https://' + host, S3_ACCESS_KEY_ID=f'GK{len(seen):024x}',
                              S3_SECRET_ACCESS_KEY=f'{len(seen):064x}')
                check(name, app, values, seen)
                with self.assertRaises(SystemExit):
                    check(name, app, values, seen)
                for field in values:
                    with self.assertRaises(SystemExit):
                        check(name, app, {**values, field: 'wrong'}, set())


if __name__ == '__main__':
    unittest.main()
