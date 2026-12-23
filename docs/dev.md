# Dev

One site per app where a pull request can be tried. In between, each site runs the same release as
production. To deploy a pull request, comment `/deploy` as described in
[Shared dev](https://github.com/chalmers-choir/.github/blob/main/docs/shared-dev.md). The
[addresses](architecture.md#environments) all start with `dev`.

The sites are public and share a server with production. Deploy only code you trust, and use made-up data.

## How a deployment works

1. The app's workflow builds images from the pull request and starts
   [*Update shared dev*](https://github.com/chalmers-choir/csk-infra/actions/workflows/pin-dev.yml) here.
2. That writes the new versions to the `dev` branch, together with the app's current `base/` file from
   `main`, and calls the app's webhook.
3. Portainer deploys the branch. The app's workflow waits for the new version to answer.

Nothing is merged between `dev` and `main`. The files in `dev/` on `main` are only used to set up an app
the first time.

### Releases

When a release has been deployed and checked in production, *Update shared dev* also deploys it here, and
replaces any pull request that was on the site. Comment `/deploy` again to put the pull request back. If a
release needs a new required setting, [add it to dev](#change-its-settings) too.

If it fails, production is not affected. The production pull request gets a comment with ❌.

To deploy production's release by hand, run *Update shared dev* on `main` with only the app chosen.

## Recovery

| What failed | What to do |
| --- | --- |
| The app's *Deploy PR to shared dev* run, while building | Fix the pull request, or rerun it. If it is old, update its branch first |
| *Update shared dev*, at `Notify Portainer` | Rerun the failed job. If it fails again, the [webhook](#webhooks) is wrong |
| *Update shared dev*, before that | Comment `/deploy` again. For a release, start a new run with only the app chosen |
| *Update shared dev*, at `Check the release` | Look at the stack `<app>-dev` in Portainer. See [The app doesn't start](troubleshooting.md#the-app-doesnt-start) |
| Everything passed, but the site has the old version | Look at the stack `<app>-dev` in Portainer. See [The app doesn't start](troubleshooting.md#the-app-doesnt-start) |

To check a site by hand, run `scripts/release/check-deployment.sh dev <app>`.

**To go back to an earlier build**, run *Update shared dev* on `main` with the images from the app's last
good commit on the `dev` branch. The database keeps newer migrations, so the older version may not work with it.
Deploying a pull request that contains them is usually easier.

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
6. Run `scripts/setup/wizard-hub-clients.sh --dev`, and encrypt and merge the result.
7. Create the rest. Without names, the script goes through every app and keeps those that exist:

   ```bash
   scripts/setup/wizard-portainer-stack.sh --dev
   ```

If the script times out waiting for `provision` or `setup`, look at that container's log before you run it
again.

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
