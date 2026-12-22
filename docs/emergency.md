# Deploying without GitHub Actions

Every step the workflows take is a script, so when GitHub Actions is down, out of minutes or
misbehaving, you can release and deploy from your own machine. The scripts open the same
branches, commits and PRs as the bot; the only difference you'll see is "Opened by hand" in a PR
body.

You need `git`, `gh` (`gh auth login`, with write access to the repositories), `docker` with
`buildx`, `jq` and bash. Every repository here is public, so Actions minutes don't run out in normal
use; this is for outages.

## The whole path, by hand

| Step | Normally | By hand |
| --- | --- | --- |
| 1. Tag the release | you | you: `git tag -a vX.Y.Z -m "<App> vX.Y.Z" && git push origin vX.Y.Z` |
| 2. Build and push the images | the app's release workflow | `release-images.sh` from [chalmers-choir/.github](https://github.com/chalmers-choir/.github/blob/main/scripts/README.md) |
| 3. Draft the GitHub Release | the app's release workflow | `draft-release.sh` from chalmers-choir/.github |
| 4. Publish it | you | you, on GitHub |
| 5. Deploy to staging, open the production PR | the app's and csk-infra's *Propose deployment* | `request-deployment.sh --local` from chalmers-choir/.github, or step 5b below |
| 6. Review and merge the production PR | you | you |
| 7. Redeploy | Portainer's poll | Portainer's poll, or **Pull and redeploy** |

Steps 2, 3 and 5 are each one command; [chalmers-choir/.github's scripts
README](https://github.com/chalmers-choir/.github/blob/main/scripts/README.md) shows them for an app.

### 5b. Deploy a published release from this repository

When the release is already published (step 4 worked, but the deploy didn't run), run from a
checkout of this repository:

```bash
scripts/deploy-release.sh --app csk-hub --version 0.5.0 --migrations no \
  --release-url https://github.com/chalmers-choir/csk-hub/releases/tag/v0.5.0 \
  "$(gh release view v0.5.0 -R chalmers-choir/csk-hub --json body -q .body |
     grep -oE 'ghcr\.io/[a-z0-9-]+/[a-z0-9-]+:[^@` ]+@sha256:[0-9a-f]{64}' | sort -u | tr '\n' ' ')"
```

- Add `--dry-run` first: it makes both changes in a throwaway worktree and prints them, PR bodies
  included, without pushing anything.
- `--migrations` is `yes`, `no` or `unknown`; `request-deployment.sh` works it out for you.
- It works in a temporary worktree of `origin/main`, so your checkout and its branch don't matter.
- It applies the same rules as the workflow ([releases.md](releases.md#test-release-or-real-release)):
  a test release goes to staging only and staging never moves back. With migrations set to
  `yes` or `unknown`, merge staging manually and repeat the command for a stable release.
  Without RELEASE_SHA, check environment differences and live staging yourself.

## Checks

The checks CI runs on every PR are scripts too:

```bash
scripts/check-env.sh      # each stack.env.example lists exactly the variables its files read
scripts/check-stacks.sh   # every Compose file valid on its own and merged, as Portainer reads them
shellcheck scripts/*.sh
```

## If GitHub itself is down

The scripts need GitHub for pushing branches and opening PRs, and Portainer pulls this repository
and the images from GitHub. With GitHub down, nothing can deploy through this path. To change a
running stack anyway, edit it in Portainer's web editor as a one-off, write down what you changed,
and bring this repository in line once GitHub is back: Portainer's next poll would otherwise undo
your edit.

## Hotfix when staging is ahead

Keep staging intact. Fork the base stack as an isolated temporary stack with a
separate host, network, database, secrets and disabled external delivery. Apply
the hotfix digest set and migrate a disposable representative backup. Record
migration exit status, /api/health status and version, separate web marker,
home page and app smoke results on a manually reviewed production PR with those
exact digests. Stop if isolation or verification is unavailable. Remove the
temporary stack after verification. Follow [deployment policy](deployment-policy.md)
for production checks and rollback.
