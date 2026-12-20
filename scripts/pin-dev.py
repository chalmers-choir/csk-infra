"""Publish the reviewed Hub Compose and fresh image pins on dev without checking out dev."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

PINS = 'dev/csk-hub/compose.yml'
BASE = 'base/csk-hub/compose.yml'


def git(*args, data=None):
    return subprocess.check_output(['git', *args], input=data, text=True).strip()


def pin(template, api, web):
    version = None
    for target, image, expected in [('api', api, 2), ('web', web, 1)]:
        prefix = f'ghcr.io/chalmers-choir/csk-hub-{target}:'
        match = re.fullmatch(re.escape(prefix) + r'(dev-[0-9a-f]{40}-[0-9]+-[0-9]+)@sha256:[0-9a-f]{64}', image)
        if not match or (version and match[1] != version):
            raise SystemExit('Expected matching Hub dev tags with SHA-256 image digests')
        version = match[1]
        template, count = re.subn(r'(?m)^    image: ' + re.escape(prefix) + r'\S+$', '    image: ' + image, template)
        if count != expected:
            raise SystemExit('Unexpected Hub pins template')
    return template, version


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
    commit = git('-c', 'user.name=github-actions[bot]', '-c',
                 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
                 'commit-tree', tree, '-p', parent, '-m', f'Deploy Hub {version}')
    git('push', 'origin', f'{commit}:refs/heads/dev')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        os.environ['GIT_INDEX_FILE'] = str(Path(folder) / 'index')
        main()
