"""Choose expensive offline suites. Compose and plaintext checks always run."""
import sys


def select(paths):
    suites = set()
    for path in paths:
        if path.startswith(('infrastructure/observability/', 'scripts/tests/test_observability_alerts.py',
                            'scripts/validation/check_scope.py', '.github/workflows/checks.yml')):
            suites.add('observability')
        if path.startswith(('infrastructure/drizzle-gateway/', 'infrastructure/postgres/',
                            'scripts/tests/test_database_browser.py')):
            suites.add('database_browser')
        if path.endswith('.sh'):
            suites.add('shell')
        if path.startswith(('secrets/', '.sops', 'scripts/csk', 'scripts/secrets/',
                            'scripts/tests/test_csk')):
            suites.update(('secrets_tests', 'dev'))
        elif path.startswith(('dev/', 'scripts/dev/', 'scripts/tests/test_dev',
                              '.github/workflows/deploy-dev', '.github/workflows/pin-dev')):
            suites.add('dev')
        elif path.startswith(('scripts/release/', 'scripts/tests/test_promotion',
                              'scripts/tests/test_release', 'scripts/smoke/',
                              '.github/workflows/propose-deployment', '.github/workflows/check-deployment')):
            suites.add('release')
        elif path.startswith(('scripts/', '.github/workflows/', 'base/', 'infrastructure/')):
            suites.update(('all', 'secrets_tests', 'dev', 'release', 'shell'))
    if suites.intersection(('dev', 'secrets_tests')):
        suites.add('tools')
    return suites


if __name__ == '__main__':
    for suite in sorted(select(sys.stdin.buffer.read().decode(errors='replace').split('\0'))):
        print(suite + '=true')
