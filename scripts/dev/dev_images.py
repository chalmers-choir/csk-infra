"""Shared dev applications and their allowed GHCR image layouts."""
import re
from dataclasses import dataclass
from pathlib import Path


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
# A pull request's build, or a release.
VERSION = re.compile(r'dev-[0-9a-f]{40}-[0-9]+-[0-9]+|[0-9]+\.[0-9]+\.[0-9]+(?:-[\w.-]+)?', re.ASCII)
IMAGE = re.compile(r'ghcr\.io/chalmers-choir/([a-z0-9-]+):([\w.-]+)@sha256:[0-9a-f]{64}', re.ASCII)
LINE = re.compile(r'^    image: (\S+)$', re.MULTILINE)


RESET = re.compile(r'^      RESET_REQUEST: "([0-9]+)"$', re.MULTILINE)
MIGRATE = Path(__file__).resolve().parents[2] / 'dev/migrate.ts'


def version(app, refs):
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
    if not VERSION.fullmatch(tag):
        raise SystemExit('Expected a dev build or a release')
    return tag


def images(app, compose):
    refs = LINE.findall(compose)
    if len(refs) < 2 or refs[0] != refs[1]:
        raise SystemExit('Expected migration and runtime to share an image')
    version(app, refs[1:])
    return refs[1:]


def pin(app, template, refs, reset=None):
    """The dev file for these images. `reset` is a number that is new for every request to start over."""
    images(app, template)
    tag = version(app, refs)
    replacements = iter([refs[0], *refs])
    pins = LINE.sub(lambda _: '    image: ' + next(replacements), template)
    if reset:
        pins = pins.replace('      ENVIRONMENT: development\n',
                            f'      ENVIRONMENT: development\n      RESET_REQUEST: "{reset}"\n', 1)
    return add_migrate(pins), tag


def add_migrate(pins):
    """Runs dev/migrate.ts in migrate, inline because Portainer can't mount a file from the repository."""
    script = ''.join('      ' * bool(line.strip()) + line
                     for line in MIGRATE.read_text().replace('$', '$$').splitlines(keepends=True))
    service = ('  migrate:\n'
               '    command: ["bun", "/dev-migrate.ts"]\n'
               '    configs:\n'
               '      - source: dev-migrate\n'
               '        target: /dev-migrate.ts\n')
    return (pins.replace('  migrate:\n', service, 1).rstrip('\n')
            + '\n\nconfigs:\n  dev-migrate:\n    content: |\n' + script)


def verify_branch(app, template, current):
    images(app, template)
    if current != template:
        reset = RESET.search(current)
        expected, _ = pin(app, template, images(app, current), reset and reset[1])
        if current.strip() != expected.strip():
            raise SystemExit(f'Unexpected dev Compose changes for {app.name}. '
                             'If main changed since its last deployment, deploy it again first.')
