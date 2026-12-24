"""Run deploy-release against disposable Git remotes without touching GitHub or Portainer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Promotion(unittest.TestCase):
    def test_promotion(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            infra, app = tmp/'infra', tmp/'app'
            infra.mkdir()
            app.mkdir()
            env = dict(os.environ, GITHUB_REPOSITORY='org/infra', GITHUB_ACTIONS='true',
                       GITHUB_SERVER_URL='https://github.com', ENABLED_APPS='utantill',
                       PATH=directory+':'+os.environ['PATH'], GIT_ALLOW_PROTOCOL='file',
                       GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='url.'+app.as_uri()+'.insteadOf',
                       GIT_CONFIG_VALUE_0='https://github.com/chalmers-choir/utantill.git')

            def git(repo, *args):
                return subprocess.check_output(['git', '-c', 'user.name=test', '-c',
                    'user.email=test@example.org', *args], cwd=repo, env=env, text=True).strip()

            def save(repo):
                git(repo, 'add', '.')
                git(repo, 'commit', '-qm', 'test')

            for repo in (app, infra):
                git(repo, 'init', '-qb', 'main')
            (infra/'scripts/release').mkdir(parents=True)
            for script in ['deploy-release.py', 'releases.py']:
                shutil.copy(ROOT/'scripts/release'/script, infra/'scripts/release')
            for stage in ('production', 'staging'):
                file = infra/stage/'utantill/compose.yml'
                file.parent.mkdir(parents=True)
                file.write_text('image: ghcr.io/chalmers-choir/utantill:0.0.1@sha256:'+'a'*64+'\n')

            def stub(path, body):
                path.write_text('#!/bin/sh\nset -e\n'+body)
                path.chmod(0o755)

            stub(infra/'scripts/release/check-deployment.py', 'test "$1" != "$FAIL_STAGE"')
            stub(tmp/'gh', """
case "$*" in
 "api repos/"*/check-runs"?check_name=stacks&filter=latest"*) echo "$CHECK" ;;
 "api repos/"*/releases/tags/*) echo "$RELEASE_JSON" ;;
 "api repos/"*/pulls) printf %s "$PULLS" ;;
 "pr list "*) echo "$EXISTING" ;;
 "pr merge "*) git push -q origin HEAD:main ;;
 "pr create "*) while [ "$1" != "--body-file" ]; do shift; done; cat "$2" ;;
 *) exit 1 ;;
esac
""")
            save(infra)
            git(infra,'clone','-q','--bare','.',str(tmp/'remote'))
            git(infra,'remote','add','origin',str(tmp/'remote'))
            (app/'VERSION').write_text('0.0.1')
            example = app/'.env.example'
            example.write_text('# Preview settings\nPORT=80\n')
            save(app)
            git(app,'tag','v0.0.1')
            example.write_text('PORT=80\n')

            def deploy(version, fail='', migrations='no', check='success', sha=None, flags=(), enabled='utantill'):
                if not git(app,'tag','-l','v'+version):
                    (app/'VERSION').write_text(version)
                    save(app)
                    git(app,'tag','v'+version)
                url = 'https://github.com/chalmers-choir/utantill/releases/tag/v'+version
                image = 'ghcr.io/chalmers-choir/utantill:'+version+'@sha256:'+'b'*64
                release = json.dumps(dict(draft=False, html_url=url, body='- `'+image+'`'))
                return subprocess.run(['scripts/release/deploy-release.py','--app','utantill','--version',version,
                    '--release-url',url,'--migrations',migrations,*flags,image], cwd=infra, capture_output=True,
                    env=dict(env, RELEASE_SHA=sha or git(app,'rev-parse','v'+version), FAIL_STAGE=fail,
                             CHECK=check, RELEASE_JSON=release, ENABLED_APPS=enabled))

            def verify(stage, version):
                self.assertIn(':'+version+'@', git(tmp/'remote','show','main:'+stage+'/utantill/compose.yml'))

            for check in ('failure', 'cancelled', 'skipped', 'ambiguous'):
                self.assertNotEqual(deploy('0.1.0-rc.1', check=check).returncode, 0)
                verify('staging', '0.0.1')
            result = deploy('0.1.0-rc.1')
            self.assertEqual(result.returncode,0,result.stderr)
            verify('staging','0.1.0-rc.1')
            verify('production','0.0.1')
            self.assertNotEqual(deploy('0.0.2').returncode,0)
            verify('staging','0.1.0-rc.1')
            self.assertNotEqual(deploy('0.1.0',fail='staging').returncode,0)
            verify('production','0.0.1')
            result = deploy('0.1.0')
            self.assertEqual(result.returncode,0,result.stderr)
            verify('production','0.1.0')
            def review(version, reason, migrations='no'):
                result = deploy(version, migrations=migrations)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(b'Manual merge required', result.stdout)
                self.assertIn(reason, result.stdout)
                verify('production', '0.1.0')
                return result.stdout.decode()

            invalid = deploy('0.1.1', migrations='yes', sha='0'*40)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertFalse(git(tmp/'remote', 'branch', '--list', 'deploy-staging/utantill-0.1.1'))
            review('0.1.1', b'migration status: yes', 'yes')
            review('0.1.2', b'migration status: unknown', 'unknown')
            example.write_text('# New comment\nPORT=81\n')
            body = review('0.1.3', b'Configuration changes since staging')
            verify('staging', '0.1.0')
            self.assertFalse(git(tmp/'remote', 'branch', '--list', 'deploy/utantill-0.1.3'))

            # Simulate the staging merge and the successful push check.
            branch = 'deploy-staging/utantill-0.1.3'
            git(tmp/'remote', 'branch', '-f', 'main', branch)
            git(infra, 'fetch', '-q', 'origin', 'main')
            git(infra, 'switch', '-q', '--detach', 'origin/main')
            commit = git(infra, 'rev-parse', 'HEAD')
            image = (infra/'staging/utantill/compose.yml').read_text().split()[1]
            release = dict(draft=False, body='- `'+image+'`',
                           html_url='https://github.com/chalmers-choir/utantill/releases/tag/v0.1.3')

            def resume(fail='', author='release[bot]', existing=''):
                pull = dict(merge_commit_sha=commit, merged_at='today', body=body,
                            user=dict(login=author), head=dict(ref=branch), base=dict(ref='main'))
                return subprocess.run(['scripts/release/deploy-release.py', '--app', 'utantill', '--continue-staging'],
                    cwd=infra, capture_output=True, env=dict(env, GITHUB_SHA=commit,
                        BOT_SLUG='release', PULLS=json.dumps([pull]), FAIL_STAGE=fail,
                        RELEASE_JSON=json.dumps(release), EXISTING=existing))

            production = 'deploy/utantill-0.1.3'
            self.assertEqual(resume(author='someone').returncode, 0)
            self.assertNotEqual(resume(fail='staging').returncode, 0)
            self.assertFalse(git(tmp/'remote', 'branch', '--list', production))
            result = resume()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'Configuration changes since production', result.stdout)
            self.assertIn(b'Manual merge required', result.stdout)
            self.assertTrue(git(tmp/'remote', 'branch', '--list', production))
            self.assertIn(b'Keeping existing', resume(existing='pr-url').stdout)
            verify('production', '0.1.0')

            migration = app/'apps/api/drizzle/0001.sql'
            migration.parent.mkdir(parents=True)
            migration.write_text('SELECT 1;\n')
            review('0.1.4-rc.1', b'Migration changes since staging')
            verify('staging', '0.1.3')
            git(tmp/'remote', 'branch', '-f', 'main', 'deploy-staging/utantill-0.1.4-rc.1')
            self.assertIn(b'Staging changed', resume().stderr)
            git(infra, 'switch', '-q', '--detach', 'origin/main')
            self.assertEqual(resume().stdout, b'')
            verify('production', '0.1.0')

            # A beta with migrations and new settings is on staging when production needs a fix.
            deploy('0.2.0-beta.1')
            git(tmp/'remote', 'branch', '-f', 'main', 'deploy-staging/utantill-0.2.0-beta.1')
            git(app, 'switch', '-qc', 'release/0.1', 'v0.1.0')
            ordinary = deploy('0.1.5')
            self.assertNotEqual(ordinary.returncode, 0)
            self.assertIn(b'Live pins differ', ordinary.stderr)
            verify('production', '0.1.0')

            hotfix = ['--hotfix']
            result = deploy('0.1.5', flags=hotfix, enabled='')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(b'Staging keeps 0.2.0-beta.1', result.stdout)
            self.assertNotIn(b'Manual merge required', result.stdout)
            verify('production', '0.1.0')
            self.assertIn(b'migration status: yes', deploy('0.1.5', migrations='yes', flags=hotfix).stdout)
            verify('production', '0.1.0')
            self.assertNotEqual(deploy('0.1.5', check='failure', flags=hotfix).returncode, 0)
            verify('production', '0.1.0')
            # A failing beta on staging doesn't stop the fix.
            result = deploy('0.1.5', fail='staging', flags=hotfix)
            self.assertEqual(result.returncode, 0, result.stderr)
            verify('production', '0.1.5')
            verify('staging', '0.2.0-beta.1')
            self.assertIn('CSK-Hotfix: true', git(tmp/'remote', 'log', '-1', '--format=%B', 'main'))
            self.assertEqual(deploy('0.1.5', flags=hotfix).returncode, 0)
            self.assertIn(b'Refusing production downgrade', deploy('0.1.4', flags=hotfix).stderr)
            deploy('0.3.0-beta.1')
            git(tmp/'remote', 'branch', '-f', 'main', 'deploy-staging/utantill-0.3.0-beta.1')
            self.assertIn(b'is not a fix for', deploy('0.2.1', flags=hotfix).stderr)
            verify('production', '0.1.5')


if __name__ == '__main__':
    unittest.main()
