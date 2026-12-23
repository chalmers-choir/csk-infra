#!/usr/bin/env python3
"""Check that a stack serves the release its Compose file pins, after Portainer has deployed it.

It polls https://<host>/api/health until it answers 200 with that version, and then loads the front
page. Every app answers {"status":"ok","version":"<version>"} once its database does, and 503 before
(the application contract in chalmers-choir/.github). For dev it reads the version from the dev branch.

The default timeout, 20 minutes, covers Portainer's five-minute poll and the website's first build,
which takes up to ten. It prints what it saw and exits with 1 if the check fails. Needs curl.
"""
import argparse
import json
import subprocess
import time
from pathlib import Path

from releases import APPS, pinned_version

ROOT = Path(__file__).resolve().parents[2]


def fetch(url, timeout, *flags):
    """The HTTP status and the body. The status is 000 when there was no answer."""
    # -L: the website redirects /api/health to /api/health/.
    result = subprocess.run(['curl', '-sSL', *flags, '--max-time', str(timeout), '-w', '\n%{http_code}', url],
                            capture_output=True, text=True, errors='replace')
    body, _, code = result.stdout.rpartition('\n')
    return code or '000', body


def pinned(environment, app):
    path = f'{environment}/{app.name}/compose.yml'
    if environment != 'dev':
        return pinned_version(app, (ROOT / path).read_text())
    subprocess.run(['git', 'fetch', '--quiet', 'origin', 'refs/heads/dev'], cwd=ROOT, check=True)
    return pinned_version(app, subprocess.check_output(['git', 'show', 'FETCH_HEAD:' + path], cwd=ROOT, text=True))


def health(host):
    code, body = fetch(f'https://{host}/api/health', 10)
    try:
        answer = json.loads(body)
        return code, answer.get('status'), answer.get('version')
    except (ValueError, AttributeError):
        return code, None, None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('environment', choices=['production', 'staging', 'dev'])
    parser.add_argument('app', choices=APPS)
    parser.add_argument('--timeout', type=int, default=1200, metavar='SECONDS')
    parser.add_argument('--print-host', action='store_true', help='print the address and stop')
    args = parser.parse_args()
    app = APPS[args.app]
    host = app.host(args.environment)
    if args.print_host:
        print(host)
        return
    expected = pinned(args.environment, app)

    print(f'Waiting for https://{host} to serve {app.name} {expected} (at most {args.timeout}s)', flush=True)
    deadline = time.monotonic() + args.timeout
    last = ''
    while True:
        code, status, version = health(host)
        seen = f"{code} {version or 'no version'}"
        if (code, status, version) == ('200', 'ok', expected):
            if not app.split:
                break
            # The web image is separate, and says which version it is in its own file.
            web_code, web = fetch(f'https://{host}/build-version.txt', 5, '-f')
            if web.strip() == expected:
                break
            seen += f", web {web.strip() if web_code == '200' else 'unavailable'}"
        if seen != last:
            print(f'  /api/health: {seen}', flush=True)
            last = seen
        if time.monotonic() >= deadline:
            raise SystemExit(f'✗ {app.name} on {host} did not serve {expected} within {args.timeout}s; '
                             f'last answer: {seen}')
        time.sleep(20)

    page, _ = fetch(f'https://{host}/', 30, '-o', '/dev/null')
    if page != '200':
        raise SystemExit(f'✗ {app.name} serves {expected}, but https://{host}/ answered {page}')
    print(f'✓ {app.name} serves {expected} on https://{host}, and the front page loads')


if __name__ == '__main__':
    main()
