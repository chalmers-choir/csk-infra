"""Publish the reviewed Hub Compose and fresh image pins on dev without checking out dev."""
import os
import subprocess
import tempfile
from pathlib import Path

from dev_images import BASE, PINS, pin


def git(*args, data=None):
    return subprocess.check_output(['git', *args], input=data, text=True).strip()


def main():
    pins, version = pin(Path(PINS).read_text(), os.environ['API_IMAGE'], os.environ['WEB_IMAGE'])
    git('fetch', '--no-tags', 'origin', 'refs/heads/dev')
    parent = git('rev-parse', 'FETCH_HEAD')
    # Preserve the rest of dev. A normal push rejects concurrent branch changes.
    git('read-tree', parent)
    for path, content in [(BASE, Path(BASE).read_text()), (PINS, pins)]:
        blob = git('hash-object', '-w', '--stdin', data=content)
        git('update-index', '--add', '--cacheinfo', f'100644,{blob},{path}')
    tree = git('write-tree')
    if tree == git('rev-parse', parent + '^{tree}'):
        print('Already pinned. Retrying the webhook.')
        return
    if int(os.environ.get('GITHUB_RUN_ATTEMPT', '1')) > 1:
        raise SystemExit('Dev differs from this run. Retry refused. Start a new deployment or explicit rollback.')
    commit = git('-c', 'user.name=github-actions[bot]', '-c',
                 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                 'commit-tree', tree, '-p', parent, '-m', f'Deploy Hub {version}')
    git('push', 'origin', f'{commit}:refs/heads/dev')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        os.environ['GIT_INDEX_FILE'] = str(Path(folder) / 'index')
        main()
