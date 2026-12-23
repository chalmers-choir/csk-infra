"""Offline rollout checks with synthetic health responses."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/release'))
from releases import APPS, newer, pin, pinned_version  # noqa: E402


class Rollout(unittest.TestCase):
    def test_staging_and_production_require_both_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            curl = Path(directory) / 'curl'
            curl.write_text(r"""#!/bin/sh
case "$*" in
 */api/health) printf '{"status":"%s","version":"%s"}\n200' "$STATUS" "$API" ;;
 */build-version.txt) printf '%s\n200' "$WEB" ;;
 *) printf '\n200' ;;
esac
""")
            curl.chmod(0o755)
            for env in ('staging', 'production'):
                expected = pinned_version(APPS['csk-hub'], (ROOT / env / 'csk-hub/compose.yml').read_text())
                for api, web, status in [(expected, 'old', 'ok'), ('old', expected, 'ok'),
                                         (expected, expected, 'down'), (expected, expected, 'ok')]:
                    result = subprocess.run(['scripts/release/check-deployment.py', '--timeout', '0', env, 'csk-hub'],
                        cwd=ROOT, capture_output=True, env=dict(os.environ, PATH=directory+':'+os.environ['PATH'],
                                                               API=api, WEB=web, STATUS=status))
                    self.assertEqual(result.returncode == 0, api == web == expected and status == 'ok')

    def test_precedence(self):
        versions = ['0.5.0', '0.6.0-beta.1', '0.6.0-rc.2', '0.6.0-rc.10', '0.6.0']
        for i, new in enumerate(versions):
            for j, old in enumerate(versions):
                self.assertEqual(newer(new, old), i > j)
        self.assertTrue(newer('0.6.0-rc.1.1', '0.6.0-rc.1'))
        self.assertTrue(newer('0.10.0', '0.9.9'))
        with self.assertRaises(SystemExit):
            newer('v0.6.0', '0.5.0')

    def test_pin_needs_every_image_of_the_release(self):
        app = APPS['csk-hub']
        compose = (ROOT / 'staging/csk-hub/compose.yml').read_text()
        refs = [f'ghcr.io/chalmers-choir/{image}:9.0.0@sha256:' + 'c' * 64 for image in app.images]
        pinned = pin(app, compose, '9.0.0', refs)
        self.assertEqual(pinned_version(app, pinned), '9.0.0')
        self.assertEqual(pinned.count(refs[0]) + pinned.count(refs[1]), compose.count('image: '))
        for wrong in (refs[:1], [*refs, refs[0]], [refs[0], refs[1].replace('9.0.0', '9.0.1')],
                      [refs[0], refs[1].replace('chalmers-choir', 'someone')],
                      [refs[0], refs[1].replace('hub-web', 'bookie-web')], [refs[0], refs[1][:-1]]):
            with self.assertRaises(SystemExit):
                pin(app, compose, '9.0.0', wrong)


if __name__ == '__main__':
    unittest.main()
