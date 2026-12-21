# Shared dev

Each app has one shared preview. Deploying a PR replaces that app's previous build,
keeps its data and runs its migrations. Deploy trusted code only. The sites are
public and share a Docker host with production. Use synthetic dev data.

| Repository | Host under chalmerssangkor.se | Webhook secret in csk-infra's dev environment |
| --- | --- | --- |
| csk-hub | dev-portal | HUB_DEV_WEBHOOK |
| csk-bookie | dev-bookie | BOOKIE_DEV_WEBHOOK |
| klokkylen | dev-klokkylen | KLOKKYLEN_DEV_WEBHOOK |
| utantill | dev-utantill | UTANTILL_DEV_WEBHOOK |
| chalmers-sangkor | dev | CHALMERS_SANGKOR_DEV_WEBHOOK |

## Upgrade the existing Hub setup

1. Point the four new app hostnames and `dev-s3.chalmerssangkor.se` at
   `portainer.chs.se` with CNAMEs. Leave the existing Hub record in place.
2. From updated infra main, recover existing credentials with your [age identity](secrets-cli.md)
   and run the secrets wizard. It generates the four additional app files and extends
   the shared database and bucket lists. Review the seven local files privately.
   Existing Hub credentials remain in place.

   ```bash
   scripts/csk secrets decrypt dev
   scripts/wizard-portainer-stack.sh --dev-secrets
   ```

   Accept the client registration prompt to open dev Hub and register the four OIDC
   clients. You can also run `scripts/wizard-hub-clients.sh --dev` later.
   Without client credentials sign-in stays unavailable. Leave live Mollie, SMTP and
   analytics credentials empty. The website uses dev Bookie and Bookie links to the
   dev website. Hub logs authentication email. Use only a test Mollie key.
3. Confirm encryption and the local commit. Review and merge the encrypted files
   into main before provisioning. Never commit `.secrets/`. If you stopped after
   editing credentials, use `scripts/csk secrets encrypt dev` and review and commit the
   encrypted files before generating again.
4. From updated main, run the wizard for the new apps with Docker Compose 2.24.4+,
   GitHub CLI and the local Portainer operator key.

   ```bash
   scripts/wizard-portainer-stack.sh --dev csk-bookie klokkylen utantill chalmers-sangkor
   ```

   Review the proposed commit initializing missing Compose paths on the existing
   `dev` branch. It preserves Hub's deployed pins. Review the Portainer changes too.
   The shared Postgres and Garage stacks may restart while adding the new roles,
   databases, keys, buckets and browser upload routes. Existing credentials must match.
   The wizard waits for both setup jobs to exit successfully before creating apps.
   The five-minute timeout applies to each job. Inspect their logs before retrying.
5. Accept the prompt for each new webhook. URLs go to GitHub through stdin and stay
   out of Git. The wizard reports existing repository secrets by name. A listed
   `CSK_INFRA_TOKEN` does not need replacing. If a token is absent, check inherited
   secrets first, then use `scripts/wizard-infra-token.sh --dev <app>` if needed.
   The token needs Actions read/write on csk-infra only. A name check cannot verify
   token expiry, approval or scope.

## New installation

Set up all DNS records above. Generate secrets without the initial decrypt step and
skip client registration until Hub is available. Merge the ciphertext. Create the
`dev` environment in **csk-infra → Settings → Environments** and restrict deployments
to the branch `main`. Run `scripts/wizard-portainer-stack.sh --dev csk-hub` first.
The wizard can create the dev branch from merged main, the internal `csk-dev-database`
bridge, the external `csk-dev-postgres-data` volume and both data stacks.
Bootstrap a dev Hub administrator as in [setup](setup.md). Register clients, encrypt
and merge their credentials, then provision the other four apps. Omit app arguments
to process all five. Existing app stacks are kept. Use [plan and apply](secrets-cli.md)
to update credentials on already provisioned stacks.

## Receipt uploads

The website and Klokkylen use `https://dev-s3.chalmerssangkor.se` for signed URLs.
Traefik routes only `/chalmers-sangkor/` and `/klokkylen/` to Garage. Each bucket allows
only its own origin, respectively `https://dev.chalmerssangkor.se` and
`https://dev-klokkylen.chalmerssangkor.se`. Other apps use `http://csk-dev-garage:3900`.

For an existing installation, run `scripts/wizard-portainer-stack.sh --dev klokkylen`
from merged main **before** syncing storage variables. The wizard applies the new
standalone Garage Compose file when adding the Klokkylen origin. An environment-only
sync reuses the old file. Check the storage setup log, then use
`scripts/csk portainer plan dev klokkylen-dev` and the [reviewed apply](secrets-cli.md)
to update the existing API endpoint. Test a receipt upload and preview after sign-in.

## Deploy and verify

Merge the infra changes and publish the organization workflow in
[chalmers-choir/.github](https://github.com/chalmers-choir/.github) at `v1` before
merging the app callers. The original infra caller endpoint remains available for
Hub during migration. Allow each app to publish its GHCR packages and run
`scripts/wizard-ghcr.sh` to verify anonymous access to the bootstrap pins.

A writer posts a new standalone `/deploy` conversation comment on an open PR from
the same repo. The bot reacts 👍 after authorization and posts a ✅ preview link after
health checks. Editing a comment or pushing again does not redeploy. Run manually
from the default branch if preferred. For example, substitute an open PR number below.

```bash
gh workflow run dev.yml -R chalmers-choir/csk-bookie --ref main -f pr=123
scripts/check-deployment.sh dev csk-bookie
```

Hub uses master. All other apps use main. The workflow builds the PR head, publishes
digest-pinned images and dispatches `pin-dev.yml` on infra main. It updates only the
selected app's base and override on dev. Concurrent pushes for different apps retry
against the latest tree. The app webhook asks Portainer to read its Git stack on
`refs/heads/dev`. Leave forced pulls and redeployment off. No merge back to main is needed.

The workflow checks `/api/health` and the homepage. Split apps (Hub, Bookie and
Klokkylen) also need `/build-version.txt` in the web image. Update older PR branches
with the Dockerfile changes first. Single-image apps share one build across API and UI.
The deployment runner needs HTTPS access to Portainer and the public app.

## Recovery

Rerun the same infra run after a webhook failure. It only notifies when that app's
base and pins still match. If the push failed, dispatch a fresh deployment. For an
intentional rollback, check schema compatibility and start a new run of `pin-dev.yml`
on main. Select the application and supply the previous digest-pinned API or app image,
plus the web image for split apps. Rolling back images does not undo migrations.

Use `scripts/csk portainer plan dev <app>-dev` and the matching apply command to
update existing app secrets. Postgres and Garage use standalone Compose files.
Avoid simultaneous secret changes and PR deployments.
