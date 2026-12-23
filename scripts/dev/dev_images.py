"""Shared dev applications and their allowed GHCR image layouts."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    name: str
    domain: str
    database: str
    webhook: str
    split: bool

    @property
    def base(self):
        return f'base/{self.name}/compose.yml'

    @property
    def pins(self):
        return f'dev/{self.name}/compose.yml'

    @property
    def host(self):
        return self.domain + '.chalmerssangkor.se'

    @property
    def images(self):
        return [self.name + '-api', self.name + '-web'] if self.split else [self.name]


APPS = {app.name: app for app in [
    App('csk-hub', 'dev-portal', 'csk_hub', 'HUB_DEV_WEBHOOK', True),
    App('csk-bookie', 'dev-bookie', 'csk_bookie', 'BOOKIE_DEV_WEBHOOK', True),
    App('klokkylen', 'dev-klokkylen', 'csk_klokkylen', 'KLOKKYLEN_DEV_WEBHOOK', True),
    App('utantill', 'dev-utantill', 'csk_utantill', 'UTANTILL_DEV_WEBHOOK', False),
    App('chalmers-sangkor', 'dev', 'csk_sangkor', 'CHALMERS_SANGKOR_DEV_WEBHOOK', False),
]}
DEV_VERSION = re.compile(r'dev-[0-9a-f]{40}-[0-9]+-[0-9]+')
IMAGE = re.compile(r'ghcr\.io/chalmers-choir/([a-z0-9-]+):([\w.-]+)@sha256:[0-9a-f]{64}', re.ASCII)
LINE = re.compile(r'^    image: (\S+)$', re.MULTILINE)


def version(app, refs, *, bootstrap=False):
    if len(refs) != len(app.images):
        raise SystemExit(f'Expected all images for {app.name}')
    tags = set()
    for target, image in zip(app.images, refs):
        match = IMAGE.fullmatch(image)
        if not match or match[1] != target:
            raise SystemExit(f'Expected a digest-pinned {target} image')
        tags.add(match[2])
    if len(tags) != 1:
        raise SystemExit('Image tags must match')
    tag = tags.pop()
    if not bootstrap and not DEV_VERSION.fullmatch(tag):
        raise SystemExit('Expected a dev build tag')
    return tag


def images(app, compose, *, bootstrap=False):
    refs = LINE.findall(compose)
    if len(refs) < 2 or refs[0] != refs[1]:
        raise SystemExit('Expected migration and runtime to share an image')
    version(app, refs[1:], bootstrap=bootstrap)
    return refs[1:]


def pin(app, template, refs):
    images(app, template, bootstrap=True)
    tag = version(app, refs)
    replacements = iter([refs[0], *refs])
    return LINE.sub(lambda _: '    image: ' + next(replacements), template), tag


def verify_branch(app, template, current):
    images(app, template, bootstrap=True)
    if current != template:
        expected, _ = pin(app, template, images(app, current))
        if current != expected:
            raise SystemExit(f'Unexpected dev Compose changes for {app.name}')
