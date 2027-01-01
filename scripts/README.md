# Scripts

What each script is for. The guides in [`docs/`](../docs/README.md) say when to run them. Most describe their
options with `--help` or in the comment at the top.

```text
csk            encrypt settings and send them to Portainer
release/       deploy a release and check that it runs
dev/           the shared dev environment
secrets/       create and check passwords and keys
setup/         guides for creating stacks, Hub clients and tokens
validation/    checks of the Compose files
tests/         tests of the scripts
```

## For operating the apps

Safe to run again, and those that change something ask first or show what they will do.

| Script | What it does | Changes |
| --- | --- | --- |
| `csk secrets` | [Encrypts and restores](../docs/secrets-cli.md) the stacks' settings | `secrets/` or `.secrets/` |
| `csk portainer` | [Sends settings to Portainer](../docs/environment.md#change-a-value). `plan` only compares | The stack, which restarts |
| `csk check-sync` | [Compares every stack in Portainer with Git](../docs/environment.md#check-that-git-and-portainer-match), and says how to fix what differs | Nothing |
| `secrets/generate-secrets.py` | Creates missing passwords and keys, for production, `--staging` or `--dev`. Keeps existing values, and leaves the previous file as `.bak` | `.secrets/` |
| `setup/wizard-hub-clients.sh` | Guides you through [creating Hub clients](../docs/credentials.md#hub-sign-in-clients) | `.secrets/` |
| `setup/wizard-bookie-service-client.sh` | Guides you through [setting up Bookie website refresh](../docs/credentials.md#bookie-website-refresh); DEV generates matching seed credentials | `.secrets/` |
| `setup/wizard-service-clients.sh` | Prepares the [remaining service clients](../docs/credentials.md#portfolio-service-clients), without grants | `.secrets/` |
| `setup/wizard-ops-service-client.sh` | Guides you through [setting up or extending an Ops diagnostics service client](../docs/credentials.md#csk-ops-read-diagnostics); DEV generates matching seed credentials | `.secrets/` |
| `setup/wizard-infra-token.sh` | Creates or renews [`CSK_INFRA_TOKEN`](../docs/credentials.md#csk_infra_token) | Secrets in the apps' repositories |
| `setup/wizard-ghcr.sh` | Checks that every image is public, and shows how to publish one | Nothing by itself |
| `setup/wizard-portainer-stack.sh` | [Creates a stack](../docs/setup.md#4-how-to-create-a-stack), or [sets up dev](../docs/dev.md#set-up-dev) with `--dev-secrets` and `--dev` | Portainer. For dev also Git and GitHub secrets |
| `release/check-deployment.py` | Waits until an app runs the version it should | Nothing |
| `release/deploy-release.py` | Deploys a release as the bot does, for [emergencies](../docs/emergency.md#deploy-from-this-repository) | Opens and merges pull requests. `--dry-run` changes nothing |

## For checking a pull request

CI runs these on every pull request.

| Script | What it checks |
| --- | --- |
| `validation/check-env.py` | Each stack's `compose.yml` and `stack.env.example` name the same variables |
| `validation/check-stacks.py` | Every Compose file is valid, alone and merged |
| `secrets/check-secrets.py` | No readable secrets are added to Git |

## Used by the workflows

*Propose deployment* runs `release/deploy-release.py`, and *Check deployment* runs it again after a staging pull
request that needed a review. `release/releases.py` lists the apps and handles versions and pins for both. The
scripts in `dev/` belong to dev.

## Changing a script

- Write new scripts in Python 3.9, with only the standard library. The wizards are Bash, since they mostly ask
  questions and open pages. `setup/portainer.py` does the work for one of them.
- Run `shellcheck scripts/*/*.sh` and the tests that cover it, such as `python3 scripts/tests/test_csk.py`.
  `validation/check_scope.py` decides which tests CI runs for a change.
- `tests/test_csk.py` and `tests/test_dev.py` need SOPS and age.
- `python3 scripts/tests/test_observability_alerts.py` evaluates the provisioned alert queries against a
  disposable, digest-pinned Loki container with synthetic logs. To use the same Loki version as a local
  executable instead of Docker, set `LOKI_BINARY` to its absolute path.
- `dev/migrate.test.ts` tests the reset of dev. Run `bun test dev/` with a PostgreSQL superuser in `TEST_DATABASE_URL`.
- `setup/wizard-library.sh` holds what the wizards share, such as asking questions and saving the answers.
- To test `secrets/generate-secrets.py`, move your `.secrets/` aside first. A second run should report every stack as
  `unchanged`.
