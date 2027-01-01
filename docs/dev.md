# Dev

One site per app where a pull request can be tried. In between, each site runs the same release as
production. To deploy a pull request, the latest `main` or the latest stable release, follow
[Shared dev](https://github.com/chalmers-choir/.github/blob/main/docs/shared-dev.md). The
[addresses](architecture.md#environments) all start with `dev`.

The sites are public and share a server with production. Deploy only code you trust, and use made-up data.
Hub's and Bookie's emails go to [Mailpit](mailpit.md).

## How a deployment works

1. The app's workflow builds images from the pull request or `main`, or finds the release's, and starts
   [*Update shared dev*](https://github.com/chalmers-choir/csk-infra/actions/workflows/pin-dev.yml) here.
2. That writes the new versions to the `dev` branch, together with the app's current `base/` file from
   `main`, and calls the app's webhook.
3. Portainer deploys the branch. The app's workflow waits for the new version to answer.

In the `migrate` container, [`dev/migrate.ts`](../dev/migrate.ts) runs the app's migrations and decides if
the site needs to [start over](#demo-data).

Nothing is merged between `dev` and `main`. Application pins in `dev/` on `main` are used to set up an
app the first time. The shared `postgres-dev` and `storage-dev` stacks instead poll `main` every minute (existing five-minute polling is also accepted):
PostgreSQL uses `infrastructure/postgres/compose.yml`; Garage uses `infrastructure/storage/compose.yml` with
`dev/storage/compose.yml` as its additional Compose file. Only the app stacks follow the `dev` branch.

### Releases

When a release has been deployed and checked in production, *Update shared dev* also deploys it here, and
replaces any pull request that was on the site. Comment `/deploy` again to put the pull request back. If a
release needs a new required setting, [add it to dev](#change-its-settings) too.

[Hotfixes](releases.md#hotfixes) are not deployed here.

If it fails, production is not affected. The production pull request gets a comment with ❌.

To put the latest stable release back by hand, run the app's *Deploy to shared dev* with `stable`. To deploy exactly the release that production has,
run *Update shared dev* on `main` with only the app chosen.

## Demo data

A site keeps its data between deployments. It starts over, which **deletes everything the app has stored on
dev**, when:

- the database has migrations that the new version doesn't, usually from another pull request;
- the new version's migrations fail on the existing data;
- the database has never had the demo data.

The container's log says why. An app version without `bun run db:seed:demo` never starts over, and neither
does Hub without `DEMO_PASSWORD` and `DEMO_SIGN_IN_CLIENTS`. Then the log has a warning instead.
The Ops service client is optional. If Bookie sign-in is configured, Hub also needs its separate service
client pair before resetting.

**To start over by hand**, run *Update shared dev* on `main` with the app and **reset** chosen. Give the
images from the app's file on the `dev` branch too, or the site gets production's release.

### Accounts

Sign in to every app through Hub in dev, with `DEMO_PASSWORD` from `.secrets/csk-hub-dev.env`:

| Account | For |
| --- | --- |
| `admin@example.com` | everything |
| `webmasteriet@example.com` | the website's administration |
| `konsertmastare@example.com` | Bookie |
| `sexmasteriet@example.com` | Klokkylen |
| `medlem@example.com` | what an ordinary member sees |

Accounts you make yourself disappear when Hub starts over. So do sign-in clients, except the ones in
`DEMO_SIGN_IN_CLIENTS`. After changing an app's client in dev, encrypt and commit it, and then run
`scripts/secrets/generate-secrets.py --dev` and [apply Hub's settings](environment.md#change-a-value).

### Bookie service client

Use the [Bookie service-client wizard](credentials.md#bookie-website-refresh) with `--dev`.
It saves or reuses one independent pair in restored Bookie and Hub DEV settings, separate from
`DEMO_SIGN_IN_CLIENTS` and the Ops service client. On reset, the updated Hub seed recreates the
Bookie service client. Apply both settings before resetting DEV Hub with the split-client seed.

### Other application service clients

[Portfolio service clients](credentials.md#portfolio-service-clients) explains how to generate the
remaining pairs and seed them on every reset without adding grants.

### Ops service client

Staging Ops also reads the five DEV apps' diagnostics. There is no DEV Ops stack. A Hub version
with service-client seeding recreates one service-only Ops client and API resources for all five
DEV applications after each reset. It reuses the Website API resource at
`https://dev.chalmerssangkor.se`, adds its diagnostics scope beside `api:website.revalidate`,
without removing Bookie's separate service grant. Do not create a second resource with that same origin.

1. Pull main and restore both settings files:

   ```bash
   scripts/csk secrets decrypt dev csk-hub-dev
   scripts/csk secrets decrypt staging csk-ops-staging
   scripts/setup/wizard-ops-service-client.sh --dev
   ```

   The wizard writes the same dedicated DEV pair to `DEMO_OPS_SERVICE_CLIENT` in the restored Hub
   file and the `development` entry of `DIAGNOSTICS_CLIENTS` in staging Ops. It generates a new pair
   only when neither file contains one. It reuses a pair from either file, preserves all other entries,
   and refuses to change anything if both already contain different pairs. Restore matching settings
   before retrying. Never copy production, staging or browser-login credentials into this DEV pair.
2. Review both redacted diffs (variable names only), encrypt both, and merge **only the encrypted
   settings** together:

   ```bash
   scripts/csk secrets diff dev csk-hub-dev
   scripts/csk secrets diff staging csk-ops-staging
   scripts/csk secrets encrypt dev csk-hub-dev
   scripts/csk secrets encrypt staging csk-ops-staging
   ```

3. Deploy a Hub build that supports this seed to DEV, so the DEV branch includes the new Compose
   overlay and seed wrapper. Pull main and review each stack plan separately:

   ```bash
   scripts/csk portainer plan dev csk-hub-dev
   scripts/csk portainer plan staging csk-ops-staging
   ```

   Apply each reviewed digest through the [normal settings procedure](environment.md#change-a-value).
   The pair goes only to DEV Hub's seed container and staging Ops' DEV target, not to the DEV API,
   other applications, or production.

4. The seed runs when Hub starts over; applying the setting alone does not add a client to an
   already seeded database. If you reused an existing manually registered DEV pair, it can continue
   to work with its existing grants until the next reset. Otherwise arrange a deliberate DEV Hub
   [reset](#demo-data) when you are ready to lose the current disposable database and stored files.
   Keep the seed pair unchanged across subsequent resets. The wizard never resets or deploys anything.

5. Sign in to staging Ops as a GitHub operator and verify current direct feature health for DEV.
   A receiver with a missing deployment or grant should show the fallback, not a successful direct read.

For an intentional DEV credential rotation, revoke the old service client, remove both encrypted
settings entries through the normal reviewed procedure, and then run the wizard to generate a fresh
matching pair. The old pair is never silently replaced. Keep manual staging and production
credentials separate.

## Recovery

| What failed | What to do |
| --- | --- |
| The app's *Deploy to shared dev* run, while building | Fix the pull request, or rerun it. If it is old, update its branch first |
| *Update shared dev*, at `Notify Portainer` | Rerun the failed job. If it fails again, the [webhook](#webhooks) is wrong |
| *Update shared dev*, before that | Comment `/deploy` again. For a release, start a new run with only the app chosen |
| *Update shared dev*, at `Check the release` | Look at the stack `<app>-dev` in Portainer. See [The app doesn't start](troubleshooting.md#the-app-doesnt-start) |
| Everything passed, but the site has the old version | Look at the stack `<app>-dev` in Portainer. See [The app doesn't start](troubleshooting.md#the-app-doesnt-start) |

To check a site by hand, run `scripts/release/check-deployment.py dev <app>`.

**To go back to an earlier build**, run *Update shared dev* on `main` with the images from the app's last
good commit on the `dev` branch. If the database has newer migrations, the site [starts over](#demo-data).

## Change its settings

As for the other environments: [change a value](environment.md#change-a-value) with `dev` and the stack
`<app>-dev`. Don't do it while a pull request is being deployed there.

## Set up dev

You need Docker Compose 2.24.4 or later, GitHub CLI and [access to Portainer](getting-started.md#4-connect-to-portainer).

1. Add DNS records for the addresses.
2. Under this repository's **Settings → Environments**, create `dev` and allow only the branch `main`.
3. Create and commit the secrets. If some exist, restore them first. Skip registering Hub clients until
   Hub is running:

   ```bash
   scripts/csk secrets decrypt dev
   scripts/setup/wizard-portainer-stack.sh --dev-secrets
   ```

   Merge the commit it makes.
4. From an updated `main`, create PostgreSQL, file storage and Hub:

   ```bash
   scripts/setup/wizard-portainer-stack.sh --dev csk-hub
   ```

   It shows what it will create before it does. It also creates the `dev` branch, the volume and the network
   if they are missing, and offers to save the webhook.
5. [Create Hub's first admin](setup.md#7-csk-hub), in the `csk-hub-dev` stack. On dev, the commands also need
   `--allow-unknown-target` before `--yes`.
6. Run `scripts/setup/wizard-hub-clients.sh --dev` and, if Bookie sign-in is configured,
   `scripts/setup/wizard-bookie-service-client.sh --dev`. Then run `scripts/secrets/generate-secrets.py --dev`
   so Hub's demo data gets the clients. Encrypt and merge the settings together.
7. Create the rest. Without names, the script goes through every app and keeps those that exist:

   ```bash
   scripts/setup/wizard-portainer-stack.sh --dev
   ```

If the script times out waiting for `provision` or `setup`, look at that container's log before you run it
again.

### Migrate existing pasted shared stacks to Git

For an installation from before shared DEV followed Git, complete the following maintenance window once.
All DEV apps will be unavailable while their shared services are down. Do not remove any volumes.

1. Compare the running settings with Git (`scripts/csk check-sync dev`), and the current Compose text
   with main. Preserve any intended settings in committed SOPS values first. Confirm the intended
   Docker endpoint, the external database network and the existing DEV volume names.
2. In Portainer, remove only `postgres-dev` and `storage-dev`. **Leave removal of volumes off.**
   Keep `csk-dev-postgres-data`, `storage-dev_garage_meta` and `storage-dev_garage_data`.
   Verify the old `storage-dev_default` network no longer exists; if it remains and is unused,
   remove only that network.
3. From updated main with `.env` loaded, run `scripts/setup/wizard-portainer-stack.sh --dev csk-hub`.
   Review the plan before confirming: it must keep the existing app stacks and create only the two
   missing shared stacks, reusing their volumes and database network. Do not replace the existing Hub webhook.
4. Verify both shared stacks show Git/main and one- or five-minute polling. Run `scripts/csk portainer plan dev postgres-dev`
   and `scripts/csk portainer plan dev storage-dev`; expect no unexpected setting changes. Confirm memory
   limits and logs in Grafana, then sign in and upload an image on DEV. The app webhook workflow is unchanged.

The wizard refuses to modify an existing pasted shared stack in place. If creating a replacement fails,
inspect its stored settings and container logs in Portainer before retrying. Do not delete volumes as a
recovery step.

### Webhooks

The setup script saves each app's webhook as a secret in the environment `dev`. Anyone who has the address
can redeploy that app, so treat it as a password.

| App | Secret |
| --- | --- |
| CSK Hub | `HUB_DEV_WEBHOOK` |
| Bookie | `BOOKIE_DEV_WEBHOOK` |
| Klokkylen | `KLOKKYLEN_DEV_WEBHOOK` |
| Utantill | `UTANTILL_DEV_WEBHOOK` |
| Website | `CHALMERS_SANGKOR_DEV_WEBHOOK` |

To save one again, rerun `scripts/setup/wizard-portainer-stack.sh --dev <app>` and accept the question about it.
