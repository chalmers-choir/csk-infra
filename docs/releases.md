# Deploy a release

For getting a published version of an app onto staging and production. To publish one, see
[Release an application](https://github.com/chalmers-choir/.github/blob/main/docs/releasing-applications.md).

## What happens by itself

1. The app's release asks this repository to deploy it. Follow it under
   [**Actions → Propose deployment**](https://github.com/chalmers-choir/csk-infra/actions/workflows/propose-deployment.yml).
2. The release bot opens *Deploy &lt;app&gt; &lt;version&gt; to staging* and merges it. If the release has
   migrations or changed settings, the pull request
   [waits for you](#merge-a-deployment-that-waits) instead.
3. Portainer deploys it within five minutes, and the workflow checks that staging runs the new version.
4. The bot opens *Deploy &lt;app&gt; &lt;version&gt;* for production. Merge it when staging looks good.
   Apps with [automatic promotion](deployment-policy.md#automatic-promotion) skip this wait.
5. When you merge a deployment yourself, [**Check deployment**](https://github.com/chalmers-choir/csk-infra/actions/workflows/check-deployment.yml)
   comments ✅ or ❌ on the pull request.

A test release, such as `0.8.0-rc.1`, stops after staging.

If a step doesn't happen, see [Troubleshooting](troubleshooting.md).

### Hotfixes

A [hotfix](https://github.com/chalmers-choir/.github/blob/main/docs/hotfixes.md) goes the same way, except
when staging runs a newer version. Then staging keeps it, steps 2 and 3 are skipped, and the production
pull request says that the version hasn't been tried on staging. Hotfixes are never deployed to dev.

## Merge a deployment that waits

The pull request says why it waits. Do this for staging first, and again for production:

1. **Settings.** If the app reads new or changed variables,
   [add them](environment.md#adding-changing-or-removing-a-variable) before you merge.
2. **Migrations.** Read the SQL since the version that runs now. Check that the previous version still
   works with the new structure, since a rollback doesn't undo it. In production, first
   [make a backup](postgres.md#backups). If the change deletes or rewrites data, plan for downtime and
   for how you would recover.
3. **Merge** when `stacks` is green and no newer version is waiting.
4. **Wait for ✅** from *Check deployment*. After staging, it also opens the production pull request.

Keep the hidden comment in the staging pull request's description. *Check deployment* needs it to open
the production one.

## Roll back

1. Check whether the release changed the database, in its release notes or the deployment pull request.
   **If the previous version can't use the new structure, don't roll back.** Release a fix instead.
   Restoring a backup loses everything written since it was made.
2. Revert the deployment pull request on GitHub and merge the revert. If settings changed in the same
   release, check that the old version still has the ones it needs.
3. Portainer deploys the previous version within five minutes. *Check deployment* confirms it.

To stop Portainer from deploying while you decide, turn off **GitOps updates** on the stack. To stop
the bot, [freeze deployments](deployment-policy.md#freeze-deployments).

The next release deploys as usual, so make sure it has the fix.

## Start a deployment by hand

If the app was released but no pull request appeared, first rerun the failed job in
[the app's *Release* run](https://github.com/chalmers-choir/.github/blob/main/docs/release-recovery.md#after-merging)
or in *Propose deployment* here. Rerunning is safe.

Otherwise, choose **Run workflow** on *Propose deployment*. The images are listed in the release notes.
Leave `sha` empty and answer `migrations` truthfully. The bot then opens the production pull request
directly after staging merges, without checking staging first, so do that yourself. If staging had to
wait for you, run the workflow again after merging it to get the production pull request. Tick `hotfix`
only for a release from a branch such as `release/0.8`.

You can also edit the versions in `staging/<app>/compose.yml` or `production/<app>/compose.yml` in a
pull request of your own. Use the same release for every image. This is the only way to move staging to
an older version.

If GitHub Actions is down, [deploy from your computer](emergency.md).

## Check a deployment by hand

```bash
git switch main && git pull
scripts/release/check-deployment.py staging csk-hub
```

It waits up to 20 minutes for the version in `staging/csk-hub/compose.yml`, then loads the front page.

## Review image vulnerability scans

[**Actions → Scan app images**](https://github.com/chalmers-choir/csk-infra/actions/workflows/scan-images.yml)
runs each Monday and can be started manually on `main`. It scans the public GHCR image digests pinned in
production and staging, including prereleases currently pinned in staging. An image shared by both environments
or by multiple services is scanned once. It does not inspect the Portainer host, old images, or dev builds.

The workflow uses Grype, reports package vulnerability matches by severity and keeps the full JSON reports as
artifacts for 30 days. A high or critical finding (even one with no available fix) marks that image's scan as
failed for review; scanner or registry failures also fail the job and are identified separately. Inspect the
affected package and available fix in its artifact, then update the dependency or base image in the application
and release normally. This is a reporting workflow, not a pull-request or deployment gate.

It does not need Portainer or registry credentials and never deploys anything.
