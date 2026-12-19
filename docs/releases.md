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
  ([staging.md](staging.md)). The steps below are for production.

## The flow

| Step | Where | Who | What happens |
| --- | --- | --- | --- |
| 1. Release PR | app repository | an app maintainer | Moves the changelog's *Unreleased* entries to `## vX.Y.Z — YYYY-MM-DD`, following the app's own contributing guide. Anything production needs (migrations, new or changed variables, breaking changes) goes under *Before upgrading*. |
| 2. Tag | app repository | the same maintainer | `git tag -a vX.Y.Z -m "<App> vX.Y.Z" && git push origin vX.Y.Z` on the merged release commit. A test release for staging is tagged `vX.Y.Z-rc.N` the same way. |
| 3. Images and draft release | app repository's Actions | the app's release workflow | Runs the app's checks on the tagged commit, builds each image once for `linux/amd64`, pushes it as `ghcr.io/<owner>/<image>:<version>` and `sha-<commit>`, and drafts a GitHub Release with the changelog section and each image pinned by digest. 0.x and `-rc` versions are pre-releases. |
| 4. Publish | app repository | an app maintainer | Reviews the draft and publishes it. Publishing deploys nothing. |
| 5. Deployment PR | this repository | **no person:** the app's *Propose deployment* workflow starts this repository's [propose-deployment.yml](../.github/workflows/propose-deployment.yml), which opens the PR as `github-actions[bot]` | Checks the image references (allowed owner, the app's own images, the right version, pinned by digest; [pin-release.sh](../scripts/pin-release.sh)), deploys them to staging if they're newer, and for a real release changes only that app's image pins in `production/<app>/compose.yml` and opens or updates the PR `Deploy <app> <version>`. It says whether the release changed migrations since the previous real release. |
| 6. Review and merge | this repository | a csk-infra maintainer, not the person who released, where possible | Reads the release notes, prepares any configuration first (*Environment variables* below), and merges at a quiet time: not during a concert or ticket sale. **Merging is the go-ahead for production.** |
| 7. Deploy | Portainer | Portainer | Its next poll (within five minutes) sees the commit and redeploys that stack: `wait-for-db`, then `migrate`, then the app. To deploy at once: open the stack, **Pull and redeploy**. |
| 8. Check | the site | whoever merged | The stack's containers run, `migrate` exited 0, the site loads, you can sign in, and one real user journey works. If not, roll back. |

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
variable, and production doesn't have it. The rule is that **the app repository says what the app
reads, and the deployment PR here brings production in line, in the same change that pins the
release.**

There are three kinds, each with its own home:

| Kind | Example | Source of truth | Lives in production in |
| --- | --- | --- | --- |
| **Runtime** | `MOLLIE_LIVE_API_KEY`, `PUBLIC_HOST` | the app's config code and its `.env.example` | the Portainer stack, declared in `base/<app>/compose.yml` (or `infrastructure/<stack>/compose.yml`) and its `stack.env.example` |
| **Wired by this repository** | the database URLs built from `POSTGRES_PASSWORD`, `S3_ENDPOINT` | `compose.yml` here | the Portainer stack (the passwords) and `compose.yml` (the rest) |
| **Build time** | Hub's `VITE_VAPID_PUBLIC_KEY` | the app's release workflow (`build-args`) | the app repository's Actions variables, baked into the image |

### When an app adds, changes or removes a variable

1. **In the app's PR:** update its config code and `.env.example`, and add a changelog entry under
   *Before upgrading* that names the variable, says whether it's required, gives its default, and
   says where the value comes from (generated, an outside account, or derived).
2. **In the deployment PR here**, whose *Variables* line lists what changed (below), push a commit
   before merging that:
   - adds or changes the variable in `base/<app>/compose.yml` (`${NAME:?Set NAME}` for a required
     one, so a missing value fails the deploy instead of starting a broken app). The pins files under
     `production/` and `staging/` read no variables, and `scripts/check-env.sh` fails if they do;
   - adds it to `stack.env.example` with a comment saying what it is and where it comes from;
   - if it's a random secret, teaches `scripts/generate-secrets.sh` to generate it (its `fill`
     function).

   Running *Propose deployment* again for the same version force-pushes its branch and drops
   this commit, so add it after the PR has settled, or put the configuration change in its own
   PR merged first.
3. **Locally:** pull, rerun `scripts/generate-secrets.sh` (it adds the new variable to
   `.secrets/<app>.env`, generated or empty), fill in anything empty, and save it to the password
   manager.
4. **In Portainer, before merging:** add the variable to the stack (**Environment variables**),
   without redeploying. Then merge.
5. **Removing a variable:** only after the release that stops reading it is deployed, remove it
   from `compose.yml` and `stack.env.example`. The next `generate-secrets.sh` run drops it from
   your `.secrets` file, and you remove it from the Portainer stack.

**Build-time variables** change in the app repository: set or change the Actions variable, then
release, because the value is in the image. Hub's VAPID public key must match the private key in
its stack ([credentials.md](credentials.md#stack-secrets)).

### What checks it

- **Every deployment PR lists variable changes.** Its *Variables* line compares the variable names
  in the app's env examples (`.env.example`, `deploy/.env.example`, `deploy/stack.env.example`,
  commented-out names included) between the version production runs and the new one, and names
  what was added or removed. It reports and never blocks, so it's still worth reading the
  changelog: a variable whose meaning changed keeps its name.
- **CI fails when a stack disagrees with its example.** `scripts/check-env.sh` runs on every PR
  here and fails when a `compose.yml` reads a variable its `stack.env.example` doesn't list, or the
  example lists one nothing reads. So step 2's two files can't drift apart, and
  `generate-secrets.sh`, which follows the examples, picks up every variable.

Neither can see whether Portainer has the value: a required variable (`${NAME:?…}`) missing there
fails the deploy with its message, which is why step 4 comes before merging.

## Proposing by hand

If the automatic PR didn't appear (no `CSK_INFRA_TOKEN`, or an expired one: the app's *Propose
deployment* run says which), run **Actions → Propose deployment → Run workflow** here with the
app, version, image references from the release notes, release link and whether it has
migrations. Or edit the pins yourself in a PR:

```yaml
x-api-image: &api-image ghcr.io/liamcco/csk-hub-api:0.2.0@sha256:…
x-web-image: &web-image ghcr.io/liamcco/csk-hub-web:0.2.0@sha256:…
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
