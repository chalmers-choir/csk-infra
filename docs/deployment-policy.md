# Deployment policy

What deploys by itself, and what waits for a person. To carry out a deployment, see
[Deploy a release](releases.md).

## When a person must merge

| Deployment | The bot merges it | A person merges it |
| --- | --- | --- |
| Staging | normally | if the release has migrations, or its settings changed |
| Production | only for apps with automatic promotion | otherwise, and always if staging had to wait |

"Changed" means compared with the versions that staging and production run now, so a release that was
skipped can't hide a change. Settings count as changed when the app's `.env.example` differs in more than
comments. If it isn't known whether there are migrations, the pull request waits.

## What is always checked

- The version, commit and images match the app's public release, and the images are the app's own.
- `stacks`, the check on every pull request here, has passed on the latest `main`.
- Staging runs exactly the version that is proposed for production, answers on `/api/health` with it and
  loads its front page. Only a [hotfix](#a-fix-while-staging-is-ahead) can skip this.
- A version never replaces a newer one. To go back, [roll back](releases.md#roll-back).

One release per app is deployed at a time. If `main` changes during a deployment, it stops and can be
rerun.

## Automatic promotion

The repository variable
[`AUTO_PROMOTE_APPS`](https://github.com/chalmers-choir/csk-infra/settings/variables/actions) lists the
apps whose releases continue to production without a person, separated by spaces. Remove an app to merge
its production deployments by hand. A run that has already started continues, so cancel it if needed.

## Freeze deployments

Merge a file named `DEPLOYMENT_FREEZE` in the repository's root. The bot then stops before its next
merge, and its runs fail with `Deployment freeze active`. Cancel runs that are already in progress.

A freeze doesn't stop people from merging, and Portainer still deploys what they merge. Remove the file
in a pull request to continue, and rerun what failed.

## A fix while staging is ahead

If staging already runs a newer version than the fix, the bot can't test the fix there. Prefer to include
it in a newer release. If it can't wait,
[release a hotfix](https://github.com/chalmers-choir/.github/blob/main/docs/hotfixes.md), which may pass
staging. The rules above still apply, except that:

- Staging is neither changed nor checked, and migrations and settings are compared with production only.
- The hotfix must have the same first two numbers as the version in production.
- Dev isn't updated.

## Who can deploy

Everyone with write access here can deploy to production. Changes to `main` go through pull requests with
a green `stacks` check, but need no approval, because the bot merges its own. The
[repository settings](https://github.com/chalmers-choir/.github/blob/main/docs/repository-settings.md)
are managed in `.github`, and the bot's key is described under
[Credentials](credentials.md#release-bot).
