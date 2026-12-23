"""Offline rollout checks with synthetic health responses."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Rollout(unittest.TestCase):
    def test_staging_and_production_require_both_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            curl = Path(directory) / 'curl'
            curl.write_text(r"""#!/bin/sh
case "$*" in
 */api/health) printf '{"status":"%s","version":"%s"}\n200' "$STATUS" "$API" ;;
 */build-version.txt) echo "$WEB" ;;
 *) echo 200 ;;
esac
""")
            curl.chmod(0o755)
            for env in ('staging', 'production'):
                expected = subprocess.check_output(
                    ['scripts/release/pin-release.sh', '--current', env + '/csk-hub/compose.yml', 'csk-hub'],
                    cwd=ROOT, text=True).strip()
                for api, web, status in [(expected, 'old', 'ok'), ('old', expected, 'ok'),
                                         (expected, expected, 'down'), (expected, expected, 'ok')]:
                    result = subprocess.run(['scripts/release/check-deployment.sh', '--timeout', '0', env, 'csk-hub'],
                        cwd=ROOT, capture_output=True, env=dict(os.environ, PATH=directory+':'+os.environ['PATH'],
                                                               API=api, WEB=web, STATUS=status))
                    self.assertEqual(result.returncode == 0, api == web == expected and status == 'ok')

    def test_precedence(self):
        versions = ['0.5.0', '0.6.0-beta.1', '0.6.0-rc.2', '0.6.0-rc.10', '0.6.0']
        for i, new in enumerate(versions):
            for j, old in enumerate(versions):
                result = subprocess.run(['scripts/release/version-newer.sh', new, old], cwd=ROOT)
                self.assertEqual(result.returncode == 0, i > j)


if __name__ == '__main__':
    unittest.main()
