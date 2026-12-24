"""The apps, their versions, and the images each environment's Compose file pins.

Run it to print the version a Compose file pins:

  python3 scripts/release/releases.py csk-hub < production/csk-hub/compose.yml
"""
import re
import sys
from dataclasses import dataclass

OWNER = 'chalmers-choir'
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?')
STABLE = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+')
IMAGE = re.compile(rf'ghcr\.io/{OWNER}/([a-z0-9-]+):([^@\s]+)@sha256:[0-9a-f]{{64}}')


@dataclass(frozen=True)
class App:
    name: str
    subdomain: str  # empty for the choir's website, which has the domain itself
    split: bool  # separate api and web images
    migrations: str = 'apps/api/drizzle'

    @property
    def repo(self):
        return f'{OWNER}/{self.name}'

    @property
    def images(self):
        return [self.name + '-api', self.name + '-web'] if self.split else [self.name]

    def host(self, environment):
        """The stack's PUBLIC_HOST (docs/architecture.md)."""
        prefix = '' if environment == 'production' else environment
        return '.'.join(filter(None, ['-'.join(filter(None, [prefix, self.subdomain])), 'chalmerssangkor.se']))


APPS = {app.name: app for app in [
    App('csk-hub', 'portal', True),
    App('csk-bookie', 'bookie', True),
    App('klokkylen', 'klokkylen', True),
    App('utantill', 'utantill', False),
    App('chalmers-sangkor', '', False, 'drizzle'),
    App('csk-ops', 'ops', False),  # no database, so no migrations either
]}


def newer(version, than):
    """Compare by semver precedence: 0.3.1 < 0.4.0-beta.2 < 0.4.0-beta.10 < 0.4.0-rc.1 < 0.4.0."""
    def key(value):
        if not VERSION.fullmatch(value):
            raise SystemExit(f'Not a version: {value}')
        core, _, pre = value.partition('-')
        # Numbers sort before words. A release sorts after its own test releases.
        return ([int(part) for part in core.split('.')], not pre,
                [(0, int(part), '') if part.isdigit() else (1, 0, part) for part in pre.split('.')])
    return key(version) > key(than)


def pinned_version(app, compose):
    match = re.search(rf'ghcr\.io/{OWNER}/{app.images[0]}:([^@\s]+)', compose)
    if not match:
        raise SystemExit(f'The Compose file pins no version of {app.name}')
    return match[1]


def pin(app, compose, version, refs):
    """Replace every pin of the app's images, once all the release's references are valid."""
    if not VERSION.fullmatch(version):
        raise SystemExit(f'Not a version: {version}')
    pins = {}
    for ref in refs:
        match = IMAGE.fullmatch(ref)
        if not match:
            raise SystemExit(f'Not a pinned GHCR reference: {ref}')
        image, tag = match.groups()
        if image not in app.images:
            raise SystemExit(f"{image} is not one of {app.name}'s images ({' '.join(app.images)})")
        if tag != version:
            raise SystemExit(f'{ref} is not version {version}')
        if f'ghcr.io/{OWNER}/{image}:' not in compose:
            raise SystemExit(f'The Compose file does not use {image}')
        if image in pins:
            raise SystemExit(f'Duplicate image {image}')
        pins[image] = ref
    for image in app.images:
        if image not in pins:
            raise SystemExit(f'The release lists no reference for {image}')
    for image, ref in pins.items():
        compose = re.sub(rf'ghcr\.io/{OWNER}/{image}:\S+', ref, compose)
    return compose


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in APPS:
        sys.exit('Give one app: ' + ', '.join(APPS))
    print(pinned_version(APPS[sys.argv[1]], sys.stdin.read()))
