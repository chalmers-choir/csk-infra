"""Choose expensive offline suites. Compose and plaintext checks always run."""
import sys


def select(paths):
    suites = set()
    for path in paths:
        if path.endswith('.sh'):
            suites.add('shell')
        if path.startswith(('secrets/', '.sops', 'scripts/csk', 'scripts/test_csk',
                            'scripts/check-secrets', 'scripts/generate-secrets')):
            suites.update(('secrets_tests', 'dev'))
        elif path.startswith(('dev/', 'scripts/dev_', 'scripts/test_dev', 'scripts/pin-dev',
                              'scripts/provision-dev', '.github/workflows/deploy-dev',
                              '.github/workflows/pin-dev')):
            suites.add('dev')
        elif path.startswith(('scripts/deploy-release', 'scripts/verify-release', 'scripts/test_promotion',
                              'scripts/test_release', 'scripts/smoke/', 'scripts/version-newer',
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
