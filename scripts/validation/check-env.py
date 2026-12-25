#!/usr/bin/env python3
"""Check that each stack's compose.yml and stack.env.example name the same variables.

A variable the Compose file reads but the example doesn't list would be missing from Portainer and
from generate-secrets.py. One the example lists but nothing reads is left over. An app's production
and staging files only pin versions over base/<app>/, so they must read no variables.

A variable that a stack can't deploy without (${NAME:?}) must also be in docs/variables.md.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCUMENTED = set(re.findall(r'`([A-Z][A-Z0-9_]*)`', (ROOT / 'docs/variables.md').read_text(encoding='utf8')))


def problems(folder):
    # $$ is a literal dollar for the container's own shell.
    compose = (folder / 'compose.yml').read_text().replace('$$', '')
    read = set(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*)', compose))
    required = set(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*):?\?', compose))
    if folder.parent.name in ('production', 'staging') and (ROOT / 'base' / folder.name).is_dir():
        if read:
            yield f'a pins file over base/{folder.name} reads variables; move them to base/{folder.name}/compose.yml'
        return
    example = folder / 'stack.env.example'
    if not example.is_file():
        yield 'no stack.env.example'
        return
    listed = set(re.findall(r'^([A-Za-z_][A-Za-z0-9_]*)=', example.read_text(), re.MULTILINE))
    if read - listed:
        yield "compose.yml reads variables stack.env.example doesn't list: " + ' '.join(sorted(read - listed))
    if listed - read:
        yield "stack.env.example lists variables compose.yml doesn't read: " + ' '.join(sorted(listed - read))
    if required - DOCUMENTED:
        yield "docs/variables.md doesn't list required variables: " + ' '.join(sorted(required - DOCUMENTED))


def main():
    failed = False
    for kind in ('infrastructure', 'base', 'production', 'staging'):
        for compose in sorted((ROOT / kind).glob('*/compose.yml')):
            stack = f'{kind}/{compose.parent.name}'
            found = list(problems(compose.parent))
            for problem in found:
                print(f'✖ {stack}: {problem}')
            if not found:
                print(f'✓ {stack}')
            failed = failed or bool(found)
    if failed:
        sys.exit('\nMake compose.yml and stack.env.example agree '
                 '(docs/environment.md#adding-changing-or-removing-a-variable).')


if __name__ == '__main__':
    main()
