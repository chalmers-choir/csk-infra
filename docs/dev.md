# Shared Hub dev

One open PR at a time runs at https://dev-portal.chalmerssangkor.se. A new deployment
replaces the previous build and keeps the same database and objects. Only deploy trusted
changes. PR code runs on GUD's shared host with access to the dev data and credentials.
Use synthetic data only. The site is public, and login email goes to the API log.

## Bootstrap once

1. Point `dev-portal.chalmerssangkor.se` at `portainer.chs.se` with a CNAME.
   Traefik handles HTTPS. Garage has no public route or DNS record.
2. Use a checkout containing the dev changes. Set up [age and SOPS](secrets-cli.md).
   For existing secrets first run `scripts/csk secrets decrypt dev`.
3. Run `scripts/wizard-portainer-stack.sh --dev-secrets`. Review the three ignored
   `.secrets/*-dev.env` files locally. The wizard asks before encryption and again
   before committing just the three SOPS files. It never pushes. To generate only,
   use `scripts/generate-secrets.sh --dev`. Leave SMTP credentials blank.
4. Merge the infra changes and encrypted files. From updated main, run
   `scripts/wizard-portainer-stack.sh --dev` with Docker Compose 2.24.4+.
   Use an operator account allowed to create Docker networks, volumes and stacks.
   Select GUD's Docker endpoint and review the proposed resources. The wizard reads
   templates and secrets from HEAD and detects the Traefik IPv4 subnet if needed.
5. Check the Postgres and Garage setup jobs, Hub migration logs and
   [health endpoint](https://dev-portal.chalmerssangkor.se/api/health).
   The first deploy uses the staging image digests. Record the Hub stack ID.

The wizard creates the internal `csk-dev-database` bridge, external
`csk-dev-postgres-data` volume and three standalone Compose stacks.
`postgres-dev` creates the Hub database and roles. `storage-dev` owns its own
Garage volumes and creates the Hub bucket. The API reaches Garage at
`http://csk-dev-garage:3900`. `csk-hub-dev` includes Redis, migrations, API and web.
Rerunning creates missing resources and leaves existing stacks alone. Inspect failed
setup jobs before retrying. These stacks do not poll Git.

## Connect Hub Actions

Merge the caller workflow on Hub's master branch. Allow Hub Actions to publish the
two existing GHCR packages and ensure Portainer can pull them.

By default Actions publishes the images and prints both digest pins in the run summary.
Keep the operator token local. In Hub, choose
**Actions → Deploy PR to shared dev → Run workflow**, select master and enter an open
same-repo PR number. Or run the following with the intended number.

```bash
gh workflow run dev.yml -R chalmers-choir/csk-hub --ref master -f pr=123
```

Run again to pick up new commits. The build resolves the PR head SHA and publishes
both targets from deploy/Dockerfile. In Portainer, open **csk-hub-dev → Editor**,
replace DEV_API_IMAGE and DEV_WEB_IMAGE with the values from the summary and update
the stack once. Check /api/health for the version in the image tag and load the homepage.

## Optional automatic deployment

Only enable this if a stack-scoped account becomes available. Set the Hub repository
variable `DEV_AUTO_DEPLOY=true` after completing the following setup.
Create a GitHub
environment named `dev` in **csk-hub** and restrict deployment branches to `master`.
Use a separate Portainer account with access limited to the Hub dev stack. Keep the
operator token and age identity out of GitHub Actions.

| Environment setting | Kind | Value |
| --- | --- | --- |
| PORTAINER_URL | Variable | HTTPS origin of Portainer, without /api |
| DEV_STACK_ID | Variable | Numeric csk-hub-dev ID printed by the wizard |
| DEV_HOST | Variable | dev-portal.chalmerssangkor.se |
| PORTAINER_API_KEY | Secret | Dedicated dev account token |

The GitHub runner needs HTTPS access to Portainer and the site.

A separate job reads the saved Compose file and
environment, changes only DEV_API_IMAGE and DEV_WEB_IMAGE to digest-pinned references,
then checks the deployed API version and homepage. Migrations use DEV_API_IMAGE too.
Portainer requires the full file and environment in the update. Avoid concurrent
manual edits. Closing a PR leaves the last deployment running.

## Maintenance

For secret updates use [plan and apply](secrets-cli.md) with `dev csk-hub-dev`,
`dev postgres-dev` or `dev storage-dev`. This preserves the saved Compose and image
references. Apply Compose changes separately in Portainer. To render Hub's file use
`docker compose -f base/csk-hub/compose.yml -f dev/csk-hub/compose.yml config --no-normalize --no-interpolate`.
For Garage use infrastructure/storage and dev/storage in that order.

To roll back, restore both previous image references in Portainer together and redeploy.
Changing images does not undo database migrations. Check schema compatibility before
switching PRs or rolling back.
