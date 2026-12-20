# Releases and deployments

How a change gets from an app's repository to production, who does each step, and what to do when
it goes wrong. The short version: **an app release builds images; staging takes them
automatically, and a merged PR here deploys them to production.**

## Test release or real release

The tag decides where a release goes:

| Tag | Shape | Goes to |
| --- | --- | --- |
| `v0.3.0-rc.1`, `v0.3.0-beta.2` | has a `-suffix` | staging only |
| `v0.3.0` | plain `vX.Y.Z` | staging, and a deployment PR for production |

- The word after the hyphen doesn't matter. Don't rely on GitHub's *pre-release* flag: the
  release workflow marks every 0.x version as one.
- **Staging never moves back.** A release updates staging only if its version is newer than the
  one staging runs, by semver: `0.3.1` < `0.4.0-rc.1` < `0.4.0`. So a hotfix `v0.3.1` released
  while staging runs `v0.4.0-rc.1` goes to production only.
- Staging deploys without review: the workflow opens a PR changing `staging/<app>/compose.yml`
  and merges it itself, and Portainer's staging stack deploys it on its next poll
  ([staging.md](staging.md)). *Check deployment* checks it as it does production (step 8) and
  comments on that PR. The steps below are for production.

## The flow

| Step | Where | Who | What happens |
| --- | --- | --- | --- |
| 1. Release PR | app repository | an app maintainer | Moves the changelog's *Unreleased* entries to `## vX.Y.Z — YYYY-MM-DD`, following the app's own contributing guide. Anything production needs (migrations, new or changed variables, breaking changes) goes under *Before upgrading*. |
| 2. Tag | app repository | the same maintainer | `git tag -a vX.Y.Z -m "<App> vX.Y.Z" && git push origin vX.Y.Z` on the merged release commit. A test release for staging is tagged `vX.Y.Z-rc.N` the same way. |
| 3. Images and draft release | app repository's Actions | the app's release workflow | Runs the app's checks on the tagged commit, builds each image once for `linux/amd64`, pushes it as `ghcr.io/<owner>/<image>:<version>` and `sha-<commit>`, and drafts a GitHub Release with the changelog section and each image pinned by digest. 0.x and `-rc` versions are pre-releases. |
| 4. Publish | app repository | an app maintainer | Reviews the draft and publishes it. Publishing deploys nothing. |
| 5. Deployment PR | this repository | **no person:** the app's *Propose deployment* workflow starts this repository's [propose-deployment.yml](../.github/workflows/propose-deployment.yml), which opens the PR as `github-actions[bot]` | Checks the image references (allowed owner, the app's own images, the right version, pinned by digest; [pin-release.sh](../scripts/pin-release.sh)), deploys them to staging if they're newer, and for a real release changes only that app's image pins in `production/<app>/compose.yml` and opens or updates the PR `Deploy <app> <version>`. It says whether the release changed migrations since the previous real release. |
| 6. Review and merge | this repository | a csk-infra maintainer, not the person who released, where possible | Reads the release notes, prepares any configuration first ([environment.md](environment.md#adding-changing-or-removing-a-variable)), and merges at a quiet time: not during a concert or ticket sale. **Merging is the go-ahead for production.** |
| 7. Deploy | Portainer | Portainer | Its next poll (within five minutes) sees the commit and redeploys that stack: `migrate`, which waits for PostgreSQL, then the app. To deploy at once: open the stack, **Pull and redeploy**. |
| 8. Check | the site | the *Check deployment* workflow, then whoever merged | The [workflow](../.github/workflows/check-deployment.yml) waits up to 20 minutes for `https://<host>/api/health` to report the new version, loads the front page, and comments ✅ or ❌ on the deployment PR ([check-deployment.sh](../scripts/check-deployment.sh)). Then you check that you can sign in and one real user journey works. If not, roll back. |

Every workflow step is a script, so the whole path runs from your own machine too
([emergency.md](emergency.md)).

The app's workflow can only *ask* for a deployment: its `CSK_INFRA_TOKEN` may start this
repository's workflow and nothing else ([credentials.md](credentials.md#github)). This
repository's workflow opens the PR with its own token and checks everything it's given, so an app
repository can't change another app's stack or any other file here.

## The shared workflows in `chalmers-choir/.github`

Steps 3 and 5 are meant to come from two reusable workflows in
[chalmers-choir/.github](https://github.com/chalmers-choir/.github), so every app releases the
same way and a fix lands once:

- `.github/workflows/release.yml`: step 3. An app passes its title, its images (name, Dockerfile,
  build target) and any build arguments. An empty build argument fails the release, so a missing
  repository variable can't produce a broken image. It doesn't push a moving `latest` tag.
- `.github/workflows/propose-deployment.yml`: step 5's first half. On a published release it reads
  the image references from the release notes, checks whether the app's migrations changed since
  the previous tag, and starts this repository's workflow with `CSK_INFRA_TOKEN`.

Each app has two short callers, pinned to a major version (`@v1`). The repository's
`workflow-templates/` holds both callers. The repository is public, so apps outside the
`chalmers-choir` organisation can call it too. Images go to the calling repository's owner, so an
app that moves to `chalmers-choir` publishes to `ghcr.io/chalmers-choir` with no workflow change;
this repository already accepts that owner.

**Today the five apps still carry their own copies** of both workflows, written before the shared
ones existed. They work the same way, but they've drifted: for example, they still push
`latest`. Moving each app to the callers is planned; until then, a fix to one copy needs copying
to the others.

## Environment variables

Variables are where an app and this repository most easily drift: an app starts reading a new
variable, and production doesn't have it. The app repository says what the app reads, and the
deployment PR here brings production in line before it's merged. The steps, and what checks them,
are in [environment.md](environment.md#adding-changing-or-removing-a-variable).

## Proposing by hand

If the automatic PR didn't appear (no `CSK_INFRA_TOKEN`, or an expired one: the app's *Propose
deployment* run says which), run **Actions → Propose deployment → Run workflow** here with the
app, version, image references from the release notes, release link and whether it has
migrations. Or edit the pins yourself in a PR:

```yaml
x-api-image: &api-image ghcr.io/chalmers-choir/csk-hub-api:0.5.0@sha256:…
x-web-image: &web-image ghcr.io/chalmers-choir/csk-hub-web:0.5.0@sha256:…
```

Use the same release for every image of a stack.

An app without a folder under `production/` gets no PR: add its stack first
([setup.md](setup.md#9-adding-a-new-app-later)).

## Roll back

Revert the deployment PR and merge the revert; Portainer redeploys the previous images.

A revert doesn't undo database migrations. If the new release changed the schema in a way the old
version can't read, don't revert: fix forward, or restore a backup only after deciding what data
written since then you can lose. Pause the stack's GitOps updates in Portainer while you decide.

## Emergency changes in Portainer

If you change a stack in Portainer's editor, copy the change into a PR here straight away.
Otherwise the next poll overwrites it.
