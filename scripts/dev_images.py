"""Validate Hub image pairs and render the reviewed dev Compose override."""
import re

BASE = 'base/csk-hub/compose.yml'
PINS = 'dev/csk-hub/compose.yml'
DEV_VERSION = re.compile(r'dev-[0-9a-f]{40}-[0-9]+-[0-9]+')
IMAGE = re.compile(r'ghcr\.io/chalmers-choir/csk-hub-(api|web):([\w.-]+)@sha256:[0-9a-f]{64}', re.ASCII)
LINE = re.compile(r'^    image: (\S+)$', re.MULTILINE)


def version(api, web, *, bootstrap=False):
    tags = set()
    for target, image in [('api', api), ('web', web)]:
        match = IMAGE.fullmatch(image)
        if not match or match[1] != target:
            raise SystemExit(f'Expected a digest-pinned Hub {target} image')
        tags.add(match[2])
    if len(tags) != 1:
        raise SystemExit('Hub API and web tags must match')
    tag = tags.pop()
    if not bootstrap and not DEV_VERSION.fullmatch(tag):
        raise SystemExit('Expected a Hub dev build tag')
    return tag


def images(compose, *, bootstrap=False):
    refs = LINE.findall(compose)
    if len(refs) != 3 or refs[0] != refs[1]:
        raise SystemExit('Expected identical migrate/API images and one web image')
    version(refs[0], refs[2], bootstrap=bootstrap)
    return refs[0], refs[2]


def pin(template, api, web):
    images(template, bootstrap=True)
    tag = version(api, web)
    replacements = iter([api, api, web])
    return LINE.sub(lambda _: '    image: ' + next(replacements), template), tag


def verify_branch(template, current):
    images(template, bootstrap=True)
    if current != template:
        expected, _ = pin(template, *images(current))
        if current != expected:
            raise SystemExit('Unexpected dev Compose changes')
