import unittest
from check_scope import select


class Scope(unittest.TestCase):
    def test_pins_only(self):
        self.assertFalse(select(['staging/csk-hub/compose.yml', 'production/utantill/compose.yml']))

    def test_mixed(self):
        self.assertEqual(select(['docs/dev.md', 'scripts/deploy-release.sh']), {'shell', 'release'})
        self.assertTrue({'tools', 'secrets_tests', 'dev'} <= select(['secrets/example.yaml']))
        self.assertTrue({'dev', 'tools'} <= select(['.github/workflows/pin-dev.yml']))

    def test_shared_files(self):
        for path in ['scripts/pin-release.sh', 'scripts/new', '.github/workflows/checks.yml']:
            self.assertIn('all', select([path]))


if __name__ == '__main__':
    unittest.main()
