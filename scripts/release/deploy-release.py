#!/usr/bin/env python3
"""Deploy one app release: to staging through a pull request, and to production through a checked one.

"Propose deployment" runs exactly this. In an emergency, run it from your own machine
(docs/emergency.md). It opens the same branches, commits and pull requests either way.

  0.3.0-rc.1, 0.3.0-beta.2   a test release: staging only
  0.3.0                      a real release: staging, and the pull request "Deploy <app> <version>"

Staging takes the release only if it is newer than the version staging/<app>/compose.yml pins. The
staging pull request is merged unless it needs a review. It all happens in a temporary worktree of
origin/main, never in your checkout. --dry-run makes both changes there and prints them, without
pushing or opening anything.

With --hotfix, for a release from a branch such as release/0.8, a newer version on staging stays there
and the release goes on to production without it.

With --continue-staging, which only "Check deployment" uses, it proposes production for the release
that a reviewed staging pull request just deployed.

Needs git and gh, signed in with write access to this repository.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from releases import APPS, IMAGE, STABLE, VERSION, newer, pin, pinned_version

ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLES = ['.env.example', 'deploy/.env.example', 'deploy/stack.env.example']
HOTFIX = 'CSK-Hotfix: true'
IN_ACTIONS = os.environ.get('GITHUB_ACTIONS') == 'true'
SERVER = os.environ.get('GITHUB_SERVER_URL', 'https://github.com')
MAX_ATTEMPTS = 3


class InfrastructureChanged(Exception):
    """Main advanced while planning a deployment; the whole plan must be rebuilt."""


def run(*args, cwd=ROOT, check=True):
    """Run a command and return its output. Errors go to the log."""
    result = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, text=True)
    if check and result.returncode:
        raise SystemExit(f"{' '.join(args[:3])} failed")
    return result.stdout.rstrip()


def succeeds(*args, cwd=ROOT):
    return subprocess.run(args, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def notice(text):
    # GitHub Actions also shows these on the run's summary.
    print(f'::notice::{text}' if IN_ACTIONS else f'▸ {text}')


def verify_release(app, version, sha, url, images, work, environments):
    """Check an automatic release against what the app published, and return the reasons to review it."""
    def verify(ok, message):
        if not ok:
            raise SystemExit(f'Refusing the release: {message}')

    verify(re.fullmatch('[0-9a-f]{40}', sha), 'expected the full SHA of its commit')
    verify(url == f'https://github.com/{app.repo}/releases/tag/v{version}', "the link isn't the release's")
    release = json.loads(run('gh', 'api', f'repos/{app.repo}/releases/tags/v{version}'))
    verify(release['draft'] is False and release['html_url'] == url, "it isn't published")
    listed = (release['body'] or '').splitlines()
    for image in images:
        verify(f'- `{image}`' in listed, f"its notes don't list {image}")

    reasons = []
    with tempfile.TemporaryDirectory() as folder:
        def git(*args, check=True):
            return run('git', *args, cwd=folder, check=check)

        def fetch_tag(name):
            git('fetch', '-q', '--depth=1', f'https://github.com/{app.repo}.git', f'refs/tags/{name}:refs/tags/{name}')

        def changed(*args):
            status = subprocess.run(['git', 'diff', '--exit-code', *args], cwd=folder,
                                    stdout=subprocess.DEVNULL).returncode
            verify(status in (0, 1), "could not compare it with what's running")
            return status == 1

        git('init', '-q')
        fetch_tag('v' + version)
        verify(git('rev-parse', f'v{version}^{{commit}}') == sha, "the tag isn't on that commit")
        verify(git('show', f'{sha}:VERSION') == version, 'VERSION names another version')
        # Compare with production too. The previous published version may never have deployed.
        for environment in environments:
            current = pinned_version(app, (work / environment / app.name / 'compose.yml').read_text())
            if current == version:
                continue
            fetch_tag('v' + current)
            if changed('v' + current, sha, '--', app.migrations):
                reasons.append(f'- Migration changes since {environment} {current}.')
            if changed('-I', '^[[:space:]]*#', 'v' + current, sha, '--', *ENV_EXAMPLES):
                reasons.append(f'- Configuration changes since {environment} {current}.')
    return reasons


def env_names(repo, tag):
    """Every variable the app's env examples name at a tag, commented-out ones too."""
    names = set()
    for example in ENV_EXAMPLES:
        result = subprocess.run(['gh', 'api', f'repos/{repo}/contents/{example}?ref={tag}', '--jq', '.content'],
                                capture_output=True, text=True)
        if result.returncode == 0:
            text = base64.b64decode(result.stdout).decode(errors='replace')
            names.update(re.findall(r'^#? ?(?:export )?([A-Z][A-Z0-9_]*)=', text, re.MULTILINE))
    return names


class Deployment:
    def __init__(self, args, work, published=None, retrying=False):
        self.app, self.version, self.images = APPS[args.app], args.version, args.images
        self.url, self.migrations, self.dry_run = args.release_url, args.migrations, args.dry_run
        self.continuing = args.continue_staging
        self.sha = args.sha
        self.hotfix = args.hotfix
        self.work = work
        self.published = published if published is not None else {}
        self.retrying = retrying
        self.branches = []
        self.reasons = []  # why a person must merge
        self.stable = bool(STABLE.fullmatch(self.version))
        staging = self.file('staging')
        self.staging_version = pinned_version(self.app, staging.read_text()) if staging.is_file() else None
        # A hotfix passes a newer version on staging, which it can't be tried on.
        self.passes_staging = bool(self.hotfix and self.staging_version
                                   and newer(self.staging_version, self.version))
        self.repo = os.environ.get('GITHUB_REPOSITORY') or run(
            'gh', 'repo', 'view', '--json', 'nameWithOwner', '-q', '.nameWithOwner')
        self.policy = f'[deployment policy]({SERVER}/{self.repo}/blob/main/docs/deployment-policy.md)'
        self.opened = ('Opened automatically when the release was published.' if IN_ACTIONS
                       else 'Opened by hand with `scripts/release/deploy-release.py`.')

    def git(self, *args):
        return run('git', *args, cwd=self.work)

    def file(self, environment):
        return self.work / environment / self.app.name / 'compose.yml'

    def pin(self, environment):
        """Pin the release's images. Returns whether that changed anything."""
        file = self.file(environment)
        old = file.read_text()
        new = pin(self.app, old, self.version, self.images)
        file.write_text(new)
        return new != old

    def review_instructions(self, environment):
        if not self.reasons:
            return []
        lines = ['', '**Manual merge required.**', *self.reasons, '',
                 'Check SQL, backups and rollback compatibility. Update stack configuration and Portainer '
                 'variables before merging.', f'See {self.policy}.']
        if environment == 'staging' and self.stable:
            if self.sha:
                lines += ['After merge, Check deployment verifies staging and opens a production PR for manual review.',
                          f'<!-- CSK-Continue: {self.sha} {self.migrations} -->']
            else:
                lines.append('After staging is healthy, repeat this deployment request to propose production.')
        return lines

    def check_freeze(self):
        if (self.work / 'DEPLOYMENT_FREEZE').exists():
            raise SystemExit('Deployment freeze active')

    def guard(self):
        self.git('fetch', '-q', 'origin', 'main')
        if self.git('rev-parse', 'origin/main') != self.git('rev-parse', 'HEAD^'):
            raise InfrastructureChanged('Infrastructure changed during deployment.')
        self.check_freeze()

    def commit(self, branch, title):
        self.git('switch', '-q', '-C', branch)
        self.branches.append(branch)
        self.git('commit', '-qam', title, '-m', f'Release: {self.url}' + self.trailer())

    def push_branch(self, branch, new_only=False):
        """Never replace a branch changed by someone else during a contention retry."""
        self.guard()
        ref = f'refs/heads/{branch}'
        if branch in self.published:
            expected = self.published[branch]
        elif new_only or self.retrying:
            expected = ''
        else:
            remote = self.git('ls-remote', '--heads', 'origin', ref)
            expected = remote.split()[0] if remote else ''
        self.git('push', '-q', f'--force-with-lease={ref}:{expected}', 'origin', branch)
        self.published[branch] = self.git('rev-parse', 'HEAD')

    def trailer(self):
        """Tells the workflows to leave dev alone, and Check deployment that a staging release is a hotfix."""
        return f'\n\n{HOTFIX}' if self.hotfix else ''

    def back_to_main(self):
        self.git('fetch', '-q', 'origin', 'main')
        self.git('switch', '-q', '--detach', 'origin/main')

    def open_pr(self, branch, title, body):
        """Open the pull request, or update its description if it is open."""
        with tempfile.NamedTemporaryFile('w', suffix='.md', encoding='utf8') as file:
            file.write(body)
            file.flush()
            state = subprocess.run(['gh', 'pr', 'view', branch, '-R', self.repo, '--json', 'state', '-q', '.state'],
                                   capture_output=True, text=True).stdout.strip()
            if state == 'OPEN':
                run('gh', 'pr', 'edit', branch, '-R', self.repo, '--body-file', file.name)
                print(run('gh', 'pr', 'view', branch, '-R', self.repo, '--json', 'url', '-q', '.url'))
            else:
                print(run('gh', 'pr', 'create', '-R', self.repo, '--base', 'main', '--head', branch,
                          '--title', title, '--body-file', file.name))

    def merge_checked(self, branch):
        # A newly opened pull request can have no check runs yet. Require explicit success on this exact
        # commit from GitHub Actions. GitHub also enforces the ruleset at merge.
        head = self.git('rev-parse', 'HEAD')
        deadline = time.monotonic() + 600
        while True:
            result = run('gh', 'api', f'repos/{self.repo}/commits/{head}/check-runs?check_name=stacks&filter=latest',
                         '--jq', '[.check_runs[] | select(.app.id == 15368 and .name == "stacks")] | '
                         'if length == 0 then "pending" elif length != 1 then "ambiguous" '
                         'else .[0].conclusion // "pending" end')
            if result == 'success':
                break
            if result != 'pending':
                raise SystemExit(f'stacks on {head} returned {result}. Leaving PR open.')
            if time.monotonic() >= deadline:
                raise SystemExit(f'Timed out waiting for stacks on {head}')
            time.sleep(5)
        self.guard()
        body = f'Release: {self.url}' + ('\n\nCSK-Verify: inline' if self.sha else '') + self.trailer()
        # From the worktree, where the branch is checked out.
        result = subprocess.run(['gh', 'pr', 'merge', branch, '-R', self.repo, '--match-head-commit', head,
                                 '--squash', '--delete-branch', '--body', body], cwd=self.work)
        if result.returncode:
            # Main may advance between guard() and the merge. Only retry if that race actually happened.
            self.guard()
            result.check_returncode()

    def verify_live(self, environment):
        if self.pin(environment):
            raise SystemExit('Live pins differ from requested release')
        subprocess.run([self.work / 'scripts/release/check-deployment.py', environment, self.app.name],
                       cwd=self.work, check=True)

    def staging(self):
        """Deploy to staging. Returns whether to go on to production."""
        name, file = self.app.name, self.file('staging')
        relative = f'staging/{name}/compose.yml'
        if self.continuing:
            # Never write staging on a retry. verify_live also checks the exact pins.
            if not succeeds('git', 'diff', '--exit-code', os.environ['GITHUB_SHA'], 'HEAD', '--', relative,
                            cwd=self.work):
                raise SystemExit('Staging changed since verification. Stopping.')
            return True
        if not file.is_file():
            notice(f'{name} has no staging stack ({relative}) yet; skipping staging.')
            return True
        current = self.staging_version
        if not newer(self.version, current):
            notice(f"Staging runs {name} {current}; {self.version} isn't newer, so staging stays.")
            return True
        self.pin('staging')
        branch, title = f'deploy-staging/{name}-{self.version}', f'Deploy {name} {self.version} to staging'
        body = '\n'.join([f'Deploys [{name} {self.version}]({self.url}) to staging (was {current}). {self.opened}',
                          '', *self.review_instructions('staging')]) + '\n'
        if self.dry_run:
            print(f'▸ Would push {branch}, open "{title}":')
            print(self.git('diff', '--stat'))
            print(body, end='')
            self.git('checkout', '-q', '--', '.')
            return not self.reasons
        self.commit(branch, title)
        self.push_branch(branch)
        self.open_pr(branch, title, body)
        if self.reasons:
            notice('Staging PR ready for manual review. No deployment performed.')
            return False
        self.merge_checked(branch)
        print(f'▸ Staging: {name} {current} → {self.version}.')
        # The production pull request starts from main as it is now, staging change included.
        self.back_to_main()
        return True

    def variables(self, deployed):
        """What changed in the app's env examples since the version production runs. It never blocks."""
        match = re.match(r'https://github\.com/([^/]+/[^/]+)/releases/', self.url)
        old, new = (env_names(match[1], 'v' + tag) for tag in (deployed, self.version)) if match else ((), ())
        if not old and not new:
            return "Unknown: couldn't compare the app's env examples. Read the release notes."
        since = f"in the app's env examples since v{deployed}, the version production runs."
        if old == new:
            return f'No variable name changes {since}'
        text = f'**Changed** {since}'
        for label, names in (('Added', new - old), ('Removed', old - new)):
            if names:
                text += f' {label}: ' + ', '.join(f'`{name}`' for name in sorted(names)) + '.'
        return text + (f' Bring `production/{self.app.name}/compose.yml`, its `stack.env.example` and the Portainer '
                       'stack in line before merging; a removed variable leaves the stack only after this release '
                       'is deployed.')

    def production_body(self, deployed):
        diff = '\n'.join(re.findall(r'^[-+][^-+].*$', self.git('diff', '-U0', '--', 'production'), re.MULTILINE))
        migrations = {
            'yes': "**Yes.** This release adds database migrations. A revert won't undo them: read the release "
                   'notes and have a backup before merging.',
            'no': 'None.',
        }.get(self.migrations, 'Unknown: check the release notes.')
        return '\n'.join([
            f'Deploys [{self.app.name} {self.version}]({self.url}). {self.opened}',
            *([f'**Hotfix.** Staging keeps {self.staging_version}, so this version has not been tried there.']
              if self.passes_staging else []),
            '', '```diff', diff, '```', '',
            *(self.review_instructions('production') or [f'- **Migrations:** {migrations}']),
            f'- **Variables:** {self.variables(deployed)}',
            '- **Configuration:** read the release notes for new or changed environment variables, and add them to '
            'the Portainer stack *before* merging.',
            '', f"Merging deploys on Portainer's next poll. See {self.policy}."]) + '\n'

    def production(self):
        name, file = self.app.name, self.file('production')
        relative = f'production/{name}/compose.yml'
        if not file.is_file():
            notice(f'{name} has no production stack ({relative}) yet; nothing to propose.')
            return
        deployed = pinned_version(self.app, file.read_text())
        if self.version != deployed and not newer(self.version, deployed):
            raise SystemExit('Refusing production downgrade')
        if not self.pin('production'):
            if self.sha:
                self.verify_live('production')
            notice(f'{relative} already pins {name} {self.version}.')
            return
        if self.version == deployed:
            raise SystemExit('Conflicting production digest')
        if self.passes_staging and self.version.split('.')[:2] != deployed.split('.')[:2]:
            raise SystemExit(f'Refusing the hotfix: production runs {deployed}, which it is not a fix for')
        branch, title = f'deploy/{name}-{self.version}', f'Deploy {name} {self.version}'
        body = self.production_body(deployed)
        if self.dry_run:
            print(f'▸ Would push {branch} and open or update "{title}":')
            print(body, end='')
            return
        self.commit(branch, title)
        if self.continuing:
            self.guard()
            existing = run('gh', 'pr', 'list', '-R', self.repo, '--head', branch, '--base', 'main', '--state', 'open',
                           '--json', 'url', '-q', '.[0].url // empty')
            if existing:
                notice(f'Keeping existing production PR {existing}.')
                return
            # A retry must never replace operator commits on a production branch.
            self.push_branch(branch, new_only=True)
        else:
            self.push_branch(branch)
        self.open_pr(branch, title, body)

        if self.reasons:
            notice('Production PR ready for manual review.')
        elif self.sha and name in os.environ.get('ENABLED_APPS', '').split():
            self.guard()
            if not self.passes_staging:
                self.verify_live('staging')
            self.merge_checked(branch)
            self.back_to_main()
            self.verify_live('production')

    def run(self):
        if IN_ACTIONS:
            bot = os.environ.get('BOT_SLUG', 'github-actions') + '[bot]'
            self.git('config', 'user.name', bot)
            self.git('config', 'user.email', f'{bot}@users.noreply.github.com')
        if not self.stable:
            notice(f'{self.version} is a test release: staging only, no production PR.')
        if self.continuing:
            self.reasons.append('- Staging required manual review.')
        if self.migrations != 'no':
            self.reasons.append(f'- Release migration status: {self.migrations}.')
        if self.sha:
            self.reasons += verify_release(self.app, self.version, self.sha, self.url, self.images, self.work,
                                           ['production'] if self.passes_staging else ['staging', 'production'])
        self.check_freeze()
        if not self.staging():
            return
        if self.sha and not self.dry_run and not self.passes_staging:
            self.verify_live('staging')
        if self.stable:
            self.production()


def staging_request(app):
    """The release a reviewed staging pull request just deployed, or nothing if this push wasn't one."""
    compose = (ROOT / 'staging' / app.name / 'compose.yml').read_text()
    version = pinned_version(app, compose)
    if not STABLE.fullmatch(version):
        return None
    # Ignore unrelated edits, rollbacks and pull requests without a verified deployment request.
    commit = os.environ['GITHUB_SHA']
    author = os.environ['BOT_SLUG'] + '[bot]'
    requests = []
    for pull in json.loads(run('gh', 'api', f"repos/{os.environ['GITHUB_REPOSITORY']}/commits/{commit}/pulls")):
        if (pull['merge_commit_sha'] == commit and pull['merged_at'] and pull['base']['ref'] == 'main'
                and pull['head']['ref'] == f'deploy-staging/{app.name}-{version}' and pull['user']['login'] == author):
            requests += re.findall(r'^<!-- CSK-Continue: ([a-f0-9]{40}) (yes|no|unknown) -->\s*$',
                                   pull['body'] or '', re.MULTILINE)
    if not requests:
        return None
    if len(requests) > 1:
        raise SystemExit('The staging pull request has more than one deployment request.')
    sha, migrations = requests[0]
    # The digests that passed staging. They are validated against the public release later.
    images = sorted({match[0] for match in IMAGE.finditer(compose)})
    return dict(version=version, sha=sha, migrations=migrations, images=images,
                hotfix=HOTFIX in run('git', 'log', '-1', '--format=%B', commit),
                release_url=f'https://github.com/{app.repo}/releases/tag/v{version}')


def parse():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--app', required=True, choices=APPS)
    parser.add_argument('--version', help='without the v')
    parser.add_argument('--release-url', metavar='URL')
    parser.add_argument('--migrations', choices=['yes', 'no', 'unknown'], default='unknown')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--hotfix', action='store_true', help='let a newer version stay on staging')
    parser.add_argument('--continue-staging', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('images', nargs='*', metavar='image',
                        help='ghcr.io/chalmers-choir/<image>:<version>@sha256:<digest>, for each of the app\'s images')
    args = parser.parse_intermixed_args()
    if args.continue_staging:
        request = staging_request(APPS[args.app])
        if request is None:
            return None
        vars(args).update(request)
        return args
    # Accept references as separate arguments or as one list, as zsh passes "$list".
    args.images = ' '.join(args.images).split()
    args.sha = os.environ.get('RELEASE_SHA', '')
    if not (args.version and args.release_url and args.images):
        parser.error('--version, --release-url and the images are required')
    if not VERSION.fullmatch(args.version):
        raise SystemExit(f'Not a version: {args.version}')
    return args


def main():
    sys.stdout.reconfigure(line_buffering=True)
    args = parse()
    if args is None:
        return
    published = {}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        # Always rebuild against fresh main: versions, release verification, freeze and review rules.
        run('git', 'fetch', '-q', 'origin', 'main')
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / 'infra'
            run('git', 'worktree', 'add', '-q', '--detach', str(work), 'origin/main')
            branches = []
            try:
                deployment = Deployment(args, work, published, retrying=attempt > 1)
                branches = deployment.branches
                deployment.run()
                return
            except InfrastructureChanged:
                if attempt == MAX_ATTEMPTS:
                    sys.exit('Infrastructure kept changing during deployment. Retry against main.')
                notice(f'Infrastructure changed during deployment. Replanning (attempt {attempt + 1}/{MAX_ATTEMPTS}).')
            except subprocess.CalledProcessError as error:
                sys.exit(f'{Path(error.cmd[0]).name} failed')
            finally:
                succeeds('git', 'worktree', 'remove', '--force', str(work))
                # The branches live on GitHub now. Drop the local copies.
                for branch in branches:
                    succeeds('git', 'branch', '-q', '-D', branch)


if __name__ == '__main__':
    main()
