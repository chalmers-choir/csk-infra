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
4. Merge the infra changes and encrypted files. From updated main, use an authenticated
   GitHub CLI and Docker Compose 2.24.4+. Create the **dev** environment in
   **chalmers-choir/csk-infra → Settings → Environments**, allowing deployments from
   the branch `main` only. The trusted workflow runs on main and writes to dev.
5. Run `scripts/wizard-portainer-stack.sh --dev`. Use a local Portainer operator key
   with permission to create networks, volumes and stacks. Select GUD's regular Docker
   endpoint. The wizard reads committed secrets, detects the Traefik IPv4 subnet if
   needed and offers to create `dev` from the merged main commit. It never resets dev.
   Review the resources and confirm provisioning.
6. Accept the prompt to install `HUB_DEV_WEBHOOK` in the infra dev environment.
   The wizard sends the URL directly to GitHub CLI through stdin. To recover after
   a failed secret write, rerun the wizard. It reuses the existing webhook.
   Treat the URL as a secret. Keep the Portainer key and age identity local.
7. Verify the Postgres and Garage setup jobs, Hub migrations and
   [health endpoint](https://dev-portal.chalmerssangkor.se/api/health).
   The initial image pins are in `dev/csk-hub/compose.yml` on main.

The wizard creates the internal `csk-dev-database` bridge and external
`csk-dev-postgres-data` volume. Two standalone stacks provide persistent data.
`postgres-dev` creates the database and roles. `storage-dev` creates the bucket
and owns its volumes. The API reaches Garage at `http://csk-dev-garage:3900`.

The regular Git-backed stack `csk-hub-dev` uses `refs/heads/dev`, Compose path
`base/csk-hub/compose.yml` and additional path `dev/csk-hub/compose.yml`.
GitOps updates use Webhook. Leave Re-pull and Force redeployment off.
Before creating Hub, the wizard waits up to five minutes per job for Postgres
`provision` and Garage `setup` to exit successfully. If a job fails or is missing,
inspect its logs, correct the data stack and rerun the wizard. The local operator
needs access to list and inspect containers on the endpoint.
The wizard preserves existing stacks. If an earlier standalone Hub dev stack exists,
inspect and retire it before provisioning Git-backed Hub. Preserve the data stacks.

## Deploy an open PR

Merge the caller on Hub's master branch after infra. Hub reuses the release workflow's
`CSK_INFRA_TOKEN` with Actions read/write on csk-infra only. If absent, run
`scripts/wizard-infra-token.sh --dev` to set it for Hub alone. Allow Hub Actions to
publish both existing GHCR packages and ensure Portainer can pull them. Allow the infra
workflow token to push dev. Restrict human writes to trusted maintainers.

Choose **Hub → Actions → Deploy PR to shared dev → Run workflow**, select master
and enter an open same-repository PR number. Or run the following.

```bash
gh workflow run dev.yml -R chalmers-choir/csk-hub --ref master -f pr=123
```

Hub builds and publishes the exact PR head. A separate job dispatches
`pin-dev.yml` on infra main with both digest-pinned images. The infra workflow
checks matching build tags, copies the reviewed Hub base and updated pins into a
commit on dev, then POSTs to the GitOps webhook. The migration and API use the same
image. Hub requires the requested version at both `/api/health` and
`/build-version.txt`, plus HTTP 200 from the homepage. PRs branched before the
web marker was introduced need the updated Hub Dockerfile to pass this check. Run again for new commits.
Closing a PR leaves the last deployment running. Never merge dev into main.

## Maintenance

If the push succeeded but the webhook failed, rerun the same **infra** run.
Reruns only notify Portainer if the current Hub Compose and both pins still match.
A stale rerun exits without writing or notifying. If the original push never
succeeded, start a new deployment. GitHub-hosted runners need HTTPS access to
Portainer and the dev site.

For an intentional rollback, check schema compatibility and start a **new** run of
`pin-dev.yml` on main with the previous matching dev image pair. Copy the full
references from a known good dev commit. This uses the current main Compose template.
Changing images does not undo migrations.

```bash
gh workflow run pin-dev.yml -R chalmers-choir/csk-infra --ref main -f "api=$API_IMAGE" -f "web=$WEB_IMAGE"
```

For secret updates use [plan and apply](secrets-cli.md) with `dev csk-hub-dev`,
`dev postgres-dev` or `dev storage-dev`. Avoid simultaneous deployments.
Update standalone infrastructure Compose separately in Portainer. For Garage,
render the merged file with the command below.

```bash
docker compose -f infrastructure/storage/compose.yml -f dev/storage/compose.yml config --no-normalize --no-interpolate
```
