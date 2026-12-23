"""Update one app on the shared branch without executing anything from dev."""
import os
import subprocess
import tempfile
from pathlib import Path

from dev_images import APPS, images, pin


def git(*args, data=None):
    return subprocess.check_output(['git', *args], input=data, text=True).strip()


def main():
    app = APPS[os.environ.get('APP', 'csk-hub')]
    refs = [ref for ref in (os.environ.get('API_IMAGE'), os.environ.get('WEB_IMAGE')) if ref]
    if not refs:
        refs = images(app, Path(f'production/{app.name}/compose.yml').read_text())
    pins, version = pin(app, Path(app.pins).read_text(), refs, os.environ.get('RESET_REQUEST'))
    # App workflows run concurrently. Rebuild the tree on top of other apps' pushes.
    for _ in range(5):
        git('fetch', '--no-tags', 'origin', 'refs/heads/dev')
        parent = git('rev-parse', 'FETCH_HEAD')
        git('read-tree', parent)
        for path, content in [(app.base, Path(app.base).read_text()), (app.pins, pins)]:
            blob = git('hash-object', '-w', '--stdin', data=content)
            git('update-index', '--add', '--cacheinfo', f'100644,{blob},{path}')
        tree = git('write-tree')
        if tree == git('rev-parse', parent + '^{tree}'):
            print('Already pinned. Retrying the webhook.')
            return
        if int(os.environ.get('GITHUB_RUN_ATTEMPT', '1')) > 1:
            raise SystemExit('Dev differs from this run. Start a fresh deployment or explicit rollback.')
        commit = git('-c', 'user.name=github-actions[bot]', '-c',
                     'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                     'commit-tree', tree, '-p', parent, '-m', f'Deploy {app.name} {version}')
        if subprocess.run(['git', 'push', 'origin', f'{commit}:refs/heads/dev']).returncode == 0:
            return
        git('fetch', '--no-tags', 'origin', 'refs/heads/dev')
        if git('rev-parse', 'FETCH_HEAD') == parent or git('diff', '--name-only', parent, 'FETCH_HEAD',
                                                           '--', app.base, app.pins):
            raise SystemExit('Push failed or this app changed concurrently. Review dev before retrying.')
    raise SystemExit('Too many concurrent pushes to dev')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        os.environ['GIT_INDEX_FILE'] = str(Path(folder) / 'index')
        main()
