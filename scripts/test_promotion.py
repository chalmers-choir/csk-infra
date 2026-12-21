"""Run deploy-release against disposable Git remotes without touching GitHub or Portainer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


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
            (infra/'scripts').mkdir()
            for script in ['deploy-release', 'verify-release', 'pin-release', 'version-newer']:
                shutil.copy(ROOT/'scripts'/(script+'.sh'), infra/'scripts')
            for stage in ('production', 'staging'):
                file = infra/stage/'utantill/compose.yml'
                file.parent.mkdir(parents=True)
                file.write_text('image: ghcr.io/chalmers-choir/utantill:0.0.1@sha256:'+'a'*64+'\n')

            def stub(path, body):
                path.write_text('#!/bin/sh\nset -e\n'+body)
                path.chmod(0o755)

            for check in ('check-env', 'check-stacks'):
                stub(infra/'scripts'/(check+'.sh'), 'exit 0')
            stub(infra/'scripts/check-deployment.sh', 'test "$1" != "$FAIL_STAGE"')
            stub(tmp/'gh', """
case "$*" in
 "api repos/"*/check-runs"?check_name=required&filter=latest"*) echo "$CHECK" ;;
 "api repos/"*/releases/tags/*) echo "$RELEASE_JSON" ;;
 "pr merge "*) git push -q origin HEAD:main ;;
 "pr create "*) echo created ;;
 *) exit 1 ;;
esac
""")
            save(infra)
            git(infra,'clone','-q','--bare','.',str(tmp/'remote'))
            git(infra,'remote','add','origin',str(tmp/'remote'))
            (app/'VERSION').write_text('0.0.1')
            save(app)
            git(app,'tag','v0.0.1')

            def deploy(version, fail='', migrations='no', check='success'):
                if not git(app,'tag','-l','v'+version):
                    (app/'VERSION').write_text(version)
                    save(app)
                    git(app,'tag','v'+version)
                url = 'https://github.com/chalmers-choir/utantill/releases/tag/v'+version
                image = 'ghcr.io/chalmers-choir/utantill:'+version+'@sha256:'+'b'*64
                release = json.dumps(dict(draft=False, html_url=url, body='- `'+image+'`'))
                return subprocess.run(['scripts/deploy-release.sh','--app','utantill','--version',version,
                    '--release-url',url,'--migrations',migrations,image], cwd=infra, capture_output=True,
                    env=dict(env, RELEASE_SHA=git(app,'rev-parse','v'+version), FAIL_STAGE=fail,
                             CHECK=check, RELEASE_JSON=release))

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
            self.assertNotEqual(deploy('0.1.1',migrations='yes').returncode,0)
            verify('staging','0.1.0')


if __name__ == '__main__':
    unittest.main()
