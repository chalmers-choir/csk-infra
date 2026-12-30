from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'validation'))
from check_scope import select  # noqa: E402


class Scope(unittest.TestCase):
    def test_pins_only(self):
        self.assertFalse(select(['staging/csk-hub/compose.yml', 'production/utantill/compose.yml']))

    def test_mixed(self):
        self.assertEqual(select(['docs/dev.md', 'scripts/release/deploy-release.py']), {'release'})
        self.assertTrue({'tools', 'secrets_tests', 'dev'} <= select(['secrets/example.yaml']))
        self.assertTrue({'dev', 'tools'} <= select(['.github/workflows/pin-dev.yml']))

    def test_observability(self):
        for path in ['infrastructure/observability/compose.yml', 'scripts/tests/test_observability_alerts.py',
                     'scripts/validation/check_scope.py', '.github/workflows/checks.yml']:
            self.assertIn('observability', select([path]))
        self.assertNotIn('observability', select(['staging/csk-hub/compose.yml']))

    def test_postgres(self):
        for path in ['infrastructure/postgres/compose.yml', 'scripts/tests/test_postgres.py']:
            self.assertIn('postgres', select([path]))
        self.assertNotIn('postgres', select(['staging/csk-hub/compose.yml']))

    def test_shared_files(self):
        for path in ['scripts/setup/wizard-library.sh', 'scripts/new', '.github/workflows/checks.yml']:
            self.assertIn('all', select([path]))


if __name__ == '__main__':
    unittest.main()
