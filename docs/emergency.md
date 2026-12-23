# Deploying without GitHub Actions

When GitHub Actions is down or misbehaving, you can release and deploy from your own computer. If GitHub
itself is down, see [below](#if-github-itself-is-down). For a single failed run, try
[release recovery](https://github.com/chalmers-choir/.github/blob/main/docs/release-recovery.md) first:
rerunning is safe, and picks up where the release stopped.

You need bash, `git`, `jq`, `docker` with `buildx`, and `gh`, signed in with write access to the
repositories. Pushing images also needs a login to ghcr.io, which `release-images.sh --help` shows.

## The whole path, by hand

| Step | Normally | By hand |
| --- | --- | --- |
| 1. Merge the PR that raises `VERSION` | you | you, see [Merging without checks](#merging-without-checks) |
| 2. Tag the merged commit | the app's *Release* workflow | `git tag` |
| 3. Build and push the images | the app's *Release* workflow | `release-images.sh` |
| 4. Publish the GitHub Release | the app's *Release* workflow | `gh release create` |
| 5. Deploy to staging and open the production PR | *Propose deployment* here | `request-deployment.sh --local` |
| 6. Merge the production PR | you, or the bot for [apps with automatic promotion](deployment-policy.md#automatic-promotion) | you |
| 7. Redeploy | Portainer's poll | Portainer's poll, or **Pull and redeploy** |

Start at the first step that hasn't happened. The scripts are in
[chalmers-choir/.github](https://github.com/chalmers-choir/.github/tree/main/scripts/release), and `--help`
describes each one. The commands below run from the app's checkout, with `.github` and `csk-infra` checked
out and up to date beside it.

### Merging without checks

Pull requests can't be merged while their required checks can't run, and not even admins can bypass that.
Run the repository's checks on your computer first ([for this one](#checks)). Then a repository admin sets
the ruleset *Repository CI* to **Disabled** under **Settings → Rules → Rulesets**, merges, and sets it back
to **Active** straight away.

### Release the version

This example releases Bookie. For another app, take the images and the migrations directory from
`.github/workflows/release.yml` in its repository. An image with a `target` is written
`<name>=<file>:<target>`.

```bash
TAG=v0.3.0
git fetch origin --tags
git tag "$TAG" <merged commit>
git push origin "$TAG"

../.github/scripts/release/release-images.sh --tag "$TAG" \
  --image csk-bookie-api=deploy/api.Dockerfile \
  --image csk-bookie-web=deploy/web.Dockerfile > ../images.txt

{ echo "## Images"; awk '{ print "- `" $2 "`" }' ../images.txt; } > ../notes.md
gh release create "$TAG" --verify-tag --generate-notes --notes-file ../notes.md
```

- For a test release, such as `v0.3.0-rc.1`, add `--prerelease` to the last command.
- Never build an image that is already published, because that replaces it. Look first with
  `docker buildx imagetools inspect ghcr.io/chalmers-choir/<image>:<version>`. If it's there, leave it out
  of the build and add its `<name> <image>:<version>@<digest>` line to `images.txt` yourself.
- The deployment reads the images from the release notes, so every image must be listed there.

### Deploy it

```bash
../.github/scripts/release/request-deployment.sh --tag "$TAG" --app csk-bookie \
  --migrations apps/api/drizzle --local ../csk-infra
```

- Add `--dry-run` first to see both changes without pushing anything.
- It looks for migrations since the previous release, not since the version that is running. If staging or
  production is further behind, use [`deploy-release.py`](#deploy-from-this-repository) with
  `--migrations unknown`.
- It opens the staging PR and waits up to ten minutes for the `stacks` check. When Actions is down it then
  stops and leaves the PR open. [Merge it yourself](#merging-without-checks), check staging, and run the
  same command again to get the production PR.

### Deploy from this repository

`request-deployment.sh` runs `scripts/release/deploy-release.py`. To run that directly for a published release, from
a checkout of this repository:

```bash
scripts/release/deploy-release.py --app csk-hub --version 0.5.0 --migrations no \
  --release-url https://github.com/chalmers-choir/csk-hub/releases/tag/v0.5.0 \
  "$(gh release view v0.5.0 -R chalmers-choir/csk-hub --json body -q .body |
     grep -oE 'ghcr\.io/[a-z0-9-]+/[a-z0-9-]+:[^@` ]+@sha256:[0-9a-f]{64}' | sort -u | tr '\n' ' ')"
```

- Add `--dry-run` first: it makes both changes in a throwaway worktree and prints them, PR bodies
  included, without pushing anything.
- `--migrations` is `yes`, `no` or `unknown`; `request-deployment.sh` works it out for you.
- It works in a temporary worktree of `origin/main`, so your checkout and its branch don't matter.
- It applies the same rules as the workflow ([deployment policy](deployment-policy.md)):
  a test release goes to staging only and staging never moves back. With migrations set to
  `yes` or `unknown`, merge staging manually and repeat the command for a stable release.
  Without RELEASE_SHA, check environment differences and live staging yourself.

## Checks

The checks CI runs on every PR are scripts too:

```bash
scripts/validation/check-env.py      # each stack.env.example lists exactly the variables its files read
scripts/validation/check-stacks.py   # every Compose file valid on its own and merged, as Portainer reads them
python3 scripts/secrets/check-secrets.py   # no plaintext secrets
shellcheck scripts/*/*.sh
```

## If GitHub itself is down

The scripts need GitHub for pushing branches and opening PRs, and Portainer pulls this repository
and the images from GitHub. With GitHub down, nothing can deploy through this path. To change a
running stack anyway, edit it in Portainer's web editor as a one-off, write down what you changed,
and bring this repository in line once GitHub is back: Portainer's next poll would otherwise undo
your edit.

## Hotfix when staging is ahead

Normally a fix is tested on staging. If staging already runs a newer version that isn't ready for production,
test the fix in a temporary stack instead, and leave staging as it is.

1. Create a temporary stack from the app's base file, with its own address, network, database and secrets.
   Turn off everything that reaches people, such as email and payments.
2. Give its database a copy that resembles production's, and deploy the fix's exact images.
3. Check that `migrate` exits with code 0, that `/api/health` and, if the app has a web image,
   `/build-version.txt` show the fix's version, and that the site works.
4. Open a pull request that puts the same images in `production/<app>/compose.yml`. Write down what you
   checked, and have someone review it.
5. Merge it, wait for *Check deployment*, and remove the temporary stack with its data.

If you can't isolate or check it properly, stop and release the fix in a newer version instead.
