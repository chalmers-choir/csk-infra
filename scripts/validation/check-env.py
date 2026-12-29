#!/usr/bin/env python3
"""Check that each stack's compose.yml and stack.env.example name the same variables.

A variable the Compose file (or its DEV overlay) reads but the example doesn't list would be missing from Portainer and
from generate-secrets.py. One the example lists but nothing reads is left over. An app's production
and staging files only pin versions over base/<app>/, so they must read no variables.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def problems(folder):
    # $$ is a literal dollar for the container's own shell.
    read = set(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*)', (folder / 'compose.yml').read_text().replace('$$', '')))
    if folder.parent.name in ('production', 'staging') and (ROOT / 'base' / folder.name).is_dir():
        if read:
            yield f'a pins file over base/{folder.name} reads variables; move them to base/{folder.name}/compose.yml'
        return
    if folder.parent.name == 'base':
        # An app may declare DEV-only variables in the shared stack example. Portainer
        # reads those only from the DEV overlay, never from staging or production.
        dev = ROOT / 'dev' / folder.name / 'compose.yml'
        if dev.is_file():
            read.update(re.findall(r'\$\{([A-Za-z_][A-Za-z0-9_]*)', dev.read_text().replace('$$', '')))
    example = folder / 'stack.env.example'
    if not example.is_file():
        yield 'no stack.env.example'
        return
    listed = set(re.findall(r'^([A-Za-z_][A-Za-z0-9_]*)=', example.read_text(), re.MULTILINE))
    if read - listed:
        yield "compose.yml reads variables stack.env.example doesn't list: " + ' '.join(sorted(read - listed))
    if listed - read:
        yield "stack.env.example lists variables compose.yml doesn't read: " + ' '.join(sorted(listed - read))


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
