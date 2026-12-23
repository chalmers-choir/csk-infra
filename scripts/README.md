# Scripts

What each script is for. The guides in [`docs/`](../docs/README.md) say when to run them. Most describe their
options with `--help` or in the comment at the top.

## For operating the apps

Safe to run again, and those that change something ask first or show what they will do.

| Script | What it does | Changes |
| --- | --- | --- |
| `csk secrets` | [Encrypts and restores](../docs/secrets-cli.md) the stacks' settings | `secrets/` or `.secrets/` |
| `csk portainer` | [Sends settings to Portainer](../docs/environment.md#change-a-value). `plan` only compares | The stack, which restarts |
| `generate-secrets.sh` | Creates missing passwords and keys, for production, `--staging` or `--dev`. Keeps existing values, and leaves the previous file as `.bak` | `.secrets/` |
| `wizard-hub-clients.sh` | Guides you through [creating Hub clients](../docs/credentials.md#hub-sign-in-clients) | `.secrets/` |
| `wizard-infra-token.sh` | Creates or renews [`CSK_INFRA_TOKEN`](../docs/credentials.md#csk_infra_token) | Secrets in the apps' repositories |
| `wizard-ghcr.sh` | Checks that every image is public, and shows how to publish one | Nothing by itself |
| `wizard-portainer-stack.sh` | [Creates a stack](../docs/setup.md#4-how-to-create-a-stack), or [sets up dev](../docs/dev.md#set-up-dev) with `--dev-secrets` and `--dev` | Portainer. For dev also Git and GitHub secrets |
| `check-deployment.sh` | Waits until an app runs the version it should | Nothing |
| `deploy-release.sh` | Deploys a release as the bot does, for [emergencies](../docs/emergency.md#deploy-from-this-repository) | Opens and merges pull requests. `--dry-run` changes nothing |

## For checking a pull request

CI runs these on every pull request.

| Script | What it checks |
| --- | --- |
| `check-env.sh` | Each stack's `compose.yml` and `stack.env.example` name the same variables |
| `check-stacks.sh` | Every Compose file is valid, alone and merged |
| `check-secrets.py` | No readable secrets are added to Git |

## Used by the workflows

`deploy-release-continue.sh`, `verify-release.sh`, `pin-release.sh` and `version-newer.sh` belong to
*Propose deployment* and *Check deployment*. `pin-dev.py`, `provision-dev.py` and `dev_images.py` belong to dev.

## Changing a script

- Run `shellcheck scripts/*.sh` and the tests that cover it, such as `python3 scripts/test_csk.py`.
  `check_scope.py` decides which tests CI runs for a change.
- `test_csk.py` and `test_dev.py` need SOPS and age.
- In the wizards, edit only what is below the `STAGES` marker. The part above is shared by all of them.
- To test `generate-secrets.sh`, move your `.secrets/` aside first. A second run should report every stack as
  `unchanged`.
