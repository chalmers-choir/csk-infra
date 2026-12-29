# Architecture

What runs where, and why it is set up this way.

## Overview

```text
browser ── HTTPS ──▶ Traefik ──▶ an app's web container ──▶ its API ──▶ PostgreSQL, one database per app
   │                    │                                      │
   └── uploads ─────────┴──▶ Garage, one bucket per app ◀──────┘
```

- **GUD runs the server**, with Docker, Portainer and Traefik. Traefik handles HTTPS and sends each
  hostname to the right container.
- **CSK Ops** has no database or files. Its production and staging stacks both show every environment, and it
  isn't on dev.
- **We run the stacks.** A stack is a group of containers that Portainer starts from one folder here.
  There is one for each app, and one each for PostgreSQL, file storage,
  [logs](observability.md) and [test emails](mailpit.md).
- **GitHub builds the images.** Each app's release publishes public images, so Portainer needs no
  registry login.

## Environments

All three share the server and Traefik, but have their own database server, file storage, Hub and
secrets. Staging and dev never hold copies of production's data.

| | Production | Staging | Dev |
| --- | --- | --- | --- |
| Purpose | real users | every release, before production | one pull request or `main` at a time |
| Deployed by | a pull request to `main` | the release bot's pull request to `main` | a `/deploy` comment, [a run by hand](dev.md) or a production release, on the `dev` branch |
| Stack name | `<app>` | `<app>-staging` | `<app>-dev` |
| CSK Hub | `portal` | `staging-portal` | `dev-portal` |
| Bookie | `bookie` | `staging-bookie` | `dev-bookie` |
| Klokkylen | `klokkylen` | `staging-klokkylen` | `dev-klokkylen` |
| Utantill | `utantill` | `staging-utantill` | `dev-utantill` |
| Website | `chalmerssangkor.se` | `staging` | `dev` |
| CSK Ops | `ops` | `staging-ops` | none |
| File storage | `s3` | `staging-s3` | `dev-s3` |
| Logs | `grafana`, for every environment | | |
| Database page (on demand) | `db` | `staging-db`, shared with dev | `staging-db` |
| Test emails | | `mailpit`, for staging and dev | |

The names are under `chalmerssangkor.se`. In DNS they point to `portainer.chs.se`.

## How a stack is put together

| File | Holds |
| --- | --- |
| `base/<app>/compose.yml` | services, networks, health checks and hostnames |
| `base/<app>/stack.env.example` | the variables the stack reads |
| `production/<app>/compose.yml`, `staging/<app>/compose.yml` | the image versions, and what else differs in that environment |
| `secrets/<environment>/<app>.enc.env` | the variables' values, encrypted |

Portainer merges the base file with the environment's file, in that order. The base file names an image
that doesn't exist, `<image>:unpinned`, so a stack that is missing its second file fails instead of
running something unexpected.

**A change in `base/` reaches staging and production at the same time.** Only versions go to staging
first.

Portainer picks up changed Compose files by itself, but not changed secrets. Those are
[sent with `scripts/csk`](environment.md#change-a-value).

## Starting an app

1. `migrate` waits for PostgreSQL, updates the database's structure and exits.
2. The app starts, only if `migrate` succeeded. A failed migration therefore stops the deployment before
   the new version runs.
3. The app answers on `/api/health` with its version, which is how a deployment is checked.

This works without special cases because every app follows the
[application contract](https://github.com/chalmers-choir/.github/blob/main/docs/application-contract.md).

## Why it is set up this way

- **Images are pinned by digest.** What runs is exactly what Git says, and every new version is a commit
  that can be reviewed and reverted. Nothing deploys from a tag alone.
- **One PostgreSQL server for all apps** means one thing to upgrade, back up and watch. The price is that
  they all stop when it does. Each app has its own database and can't open the others'.
- **Two database roles per app.** `migrate` may change the structure, and the running app may only read
  and write rows.
- **Garage for files** speaks the same protocol as Amazon S3, so moving elsewhere changes only settings.
  Files are private: the app checks access and hands out short-lived links, also for uploads.
- **Redis stays inside Hub's stack**, because it holds only short-lived state.

## Memory limits

Every container has a `mem_limit`, so that one that leaks can't take memory from the others. One that reaches
its limit is stopped, and Docker starts it again. Finished jobs such as `migrate` don't start again.

Production and staging have the same limits, so that staging shows if one is too low:

| Container | Limit |
| --- | --- |
| An app's API, and CSK Ops | 512 MB |
| Utantill | 1 GB, because importing a song unpacks up to 128 MB |
| Website | 2 GB, because it resizes images |
| `web`, which only serves files | 128 MB |
| Redis | 256 MB |
| PostgreSQL | 2 GB |
| Garage | 1 GB |

An app's limits are in its files in `production/`, `staging/` and `dev/`. Those of Redis, PostgreSQL and
Garage are shared by all environments. Change a limit in staging first. A new limit for PostgreSQL restarts it,
and every app loses its database for a few seconds.

To see how much a container uses, open it in Portainer and choose **Stats**.

## Limits to know about

- There are **no automatic backups**. See [PostgreSQL](postgres.md#backups) and
  [file storage](storage.md#backups).
- Nothing outside the server [warns when a site is down](https://github.com/chalmers-choir/csk-infra/issues/79).
- Settings are plain text in Portainer, for anyone who can open the stack or run `docker inspect`.
- This repository is public. Anyone can see stack names, variable names, versions and history.
