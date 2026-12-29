#!/usr/bin/env python3
"""Check the Git index, including force-added files, without an age identity."""
import re
import runpy
import subprocess
import sys
from pathlib import Path

cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'csk'))


def staged(path):
    return subprocess.check_output(['git', 'show', ':' + path], stderr=subprocess.DEVNULL)


def check_index():
    files = subprocess.check_output(['git', 'ls-files', '-z']).decode().split('\0')
    for path in filter(None, files):
        if '.secrets' in path.split('/') or path.endswith('.agekey'):
            sys.exit('Refusing plaintext or private key file')
        raw = staged(path)
        if re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----', raw):
            sys.exit('Refusing private key material')
        if b'AGE-SECRET-' + b'KEY-' in raw:
            sys.exit('Refusing age private key')
        if path.startswith('secrets/'):
            if not re.fullmatch(r'secrets/(production|staging|dev)/[a-z0-9-]+\.enc\.env', path):
                sys.exit('Unexpected path under secrets/')
            if cli['metadata'](raw) != cli['recipients'](staged('.sops.yaml')):
                sys.exit('Wrong SOPS recipients')
        elif path == '.example.env':
            settings = [line for line in raw.splitlines() if line and not line.startswith(b'#')]
            if settings != [
                b'PORTAINER_URL=https://portainer.chs.se',
                b'PORTAINER_API_KEY=',
                b'SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/keys.txt"',
            ]:
                sys.exit('Refusing unexpected operator template settings')
        elif path.endswith('.env') or '.env.' in path and not path.endswith('.example'):
            sys.exit('Refusing plaintext dotenv')


if __name__ == '__main__':
    try:
        check_index()
    except Exception:
        sys.exit('Could not verify staged secrets')
