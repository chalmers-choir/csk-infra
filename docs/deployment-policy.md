# Deployment policy

The app calls Propose deployment with its merged SHA, release URL, migration status
and complete GHCR digest set. The workflow runs only on main. One run per app can
deploy at a time. If a pending run is superseded, inspect main and retry the newest
eligible release. Every automatic request must match the public tag, VERSION,
release body and image allowlist. The script compares app migration and environment
files with both running pins so skipped releases cannot conceal changes.

## Enablement

1. Create a private [organization GitHub App](https://github.com/organizations/chalmers-choir/settings/apps/new).
   Give it a unique name, use the infra repository URL for its homepage, disable webhooks
   and select only this account. Under repository permissions grant Contents and Pull requests
   read/write, Checks read-only. Leave other optional permissions off.
2. Install on **csk-infra only**. Generate a private key and store the entire PEM in the
   [Actions repository secret](https://github.com/chalmers-choir/csk-infra/settings/secrets/actions)
   `CSK_RELEASE_APP_PRIVATE_KEY`. Store the Client ID in the
   [Actions repository variable](https://github.com/chalmers-choir/csk-infra/settings/variables/actions)
   `CSK_RELEASE_APP_CLIENT_ID`. Keep private keys out of the repository. Rotate by testing
   a replacement before revoking the old key.
3. The Propose deployment workflow tests token creation and access on changes to that
   workflow on main. To repeat it manually select **check_only** on main. Normal
   dispatches require version, images and release URL. Git pushes and PR operations
   use the same repository-scoped installation token. There is no fallback token.
4. Target main with an active ruleset requiring a squash PR and the GitHub Actions
   `stacks` check in the repository’s `Repository CI` ruleset on an up-to-date branch. Block deletion and force pushes. Use zero
   mandatory reviewers and no bypass actors. The bot waits up to ten minutes for a
   successful check on the exact head and rechecks main before requesting a merge.
   Retry from the latest main after a race or failed check.
5. `AUTO_PROMOTE_APPS` is a space-separated repository variable. Start with
   `csk-hub` only. Remove an app to restore manual production merges. Cancel in-flight
   runs as needed. Other apps still receive production PRs after staging verification.

## Checks

Every PR to main reports `stacks`, including pin-only changes. Compose validation,
environment checks and plaintext detection always run. The changed paths determine
which test suites and linters run. SOPS and age are cached for dev and secrets tests.
Automatic deploys verify live pins inline. Their squash commit carries
`CSK-Verify: inline` so the push verifier can skip duplicate work on bot merges.
Manual merges retain push verification and PR feedback. Operators can rerun
**Check deployment** for any stack.

## Gates and exceptions

* Commit a root DEPLOYMENT_FREEZE file to stop new deployments. Cancel in-flight
  jobs before freezing. Remove it by reviewed PR to resume and retry the run.
* The bot opens a PR for manual merge when migrations are reported or unknown,
  migration files change, or environment examples change beyond full-line comments.
  Release identity and image checks still have to pass. See the steps below.
* Verify exact staged pins, database health, version, web marker where separate,
  homepage and any executable scripts/smoke/APP (arguments environment and version).
  A failed check stops promotion. Fix forward or restore known-good pins and recheck.
* A candidate ends at staging. A stable version cannot overwrite newer staging or
  production. For an urgent stable hotfix while staging is ahead, use the isolated
  verification procedure in [emergency](emergency.md). Never use a newer staging
  version as evidence for the hotfix.
* If production fails, freeze, inspect Portainer logs and verify schema compatibility
  before reverting. A rollback changes pins through Git, never a tag. Run the
  production check again and record the outcome on the deployment PR.

## Deploying changes that need review

1. Open the staging PR linked in **Propose deployment**. A successful run can mean
   the PR is ready for review while the deployed version remains unchanged.
2. For [variable changes](environment.md#adding-changing-or-removing-a-variable),
   update Compose, stack examples and encrypted values. Apply the required settings
   in Portainer before merging. Check both stacks when changing shared Compose.
   Never paste secret values into the PR. Repeating a request can replace commits
   on an open deployment branch, so merge your edits before retrying.
3. For migrations, review SQL since the deployed version, verify backups and check
   compatibility with the previous app. Prefer expand/contract changes. Destructive
   changes require a maintenance window and tested recovery plan. Compose runs
   migrations before startup. Reverting image pins does not undo schema changes.
4. Check the version is still current, wait for green checks and merge manually.
   Wait for Portainer and **Check deployment** to confirm staging. Prereleases end here.
5. For stable releases, **Check deployment** automatically opens a production PR
   after a successful staging push check. Review the changes, prepare production
   settings and backups, then merge manually and verify production.

The release bot records the release SHA and migration status in a hidden comment
in the staging PR description. Keep that comment when editing the description.
Only the merged staging PR from the bot can trigger this continuation. It checks
the release and staged pins again and never merges production, even for apps
with automatic promotion enabled. If verification fails, fix the cause and rerun
the original **Check deployment** push run. A standalone manual check only verifies.
