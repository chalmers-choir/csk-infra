# Staging

Staging runs each app's releases on GUD's host before production gets them, with resources of its
own: its own PostgreSQL, object storage, CSK Hub, hostnames and secrets. It shares only the host
and GUD's Traefik with production, and holds seed and test data only, never a copy of
production's. The plan is [issue 24](https://github.com/chalmers-choir/csk-infra/issues/24).

## How a stack is split

Every app keeps one Compose file for both environments and a small pins file per environment:

```text
base/<app>/compose.yml        services, networks, health checks, labels; placeholder images only
base/<app>/stack.env.example  the variables, for both environments
production/<app>/compose.yml  production's image pins
staging/<app>/compose.yml     staging's image pins, plus a memory cap on each service
rendered/<env>/<app>/compose.yml  generated: base + pins merged, the one file Portainer deploys
```

Each Portainer stack's **Compose path** is its rendered file, with no additional paths.
`scripts/render-stacks.sh` makes it with `docker compose config`, keeping every `${…}` for
Portainer to fill in and leaving project, network and volume names to the stack's name. Change the
base or pins file, never the rendered one, then run the script and commit the result in the same
PR. The deploy workflow does this itself when it pins a release. CI fails a PR whose rendered file
doesn't match its base and pins files (`scripts/render-stacks.sh --check`).

Portainer used to merge the two files itself and checked each one on its own first, which broke
every stack once ([#32](https://github.com/chalmers-choir/csk-infra/pull/32),
[#33](https://github.com/chalmers-choir/csk-infra/pull/33)). The base file still names a
placeholder image (`<image>:unpinned`, a tag that's never published), so a stack that deploys it
without its pins fails to pull instead of running something.

### Moving a stack to its rendered file (once per stack)

A stack created before the rendered files reads `base/<app>/compose.yml` plus the pins file as an
additional path. Do staging first, then production at a quiet time:

1. Open the stack in Portainer. Set its **Compose path** to `rendered/<env>/<app>/compose.yml` and
   remove the additional path. Keep its name and variables.
2. **Pull and redeploy.** The project name is still the stack's name, so containers, networks and
   volumes keep their names and data.
3. **Check:** `migrate` exits with code 0 and the app starts.

If Portainer won't change the Compose path of an existing stack, note the stack's variables,
delete the stack without removing its volumes, and create it again with the same name
([setup.md](setup.md#4-how-to-create-a-stack)).

Names that would collide between the two environments are variables whose default is
production's: `DATABASE_NETWORK` (the database network), `TRAEFIK_ROUTER` (the router name on
GUD's Traefik) and, for the postgres stack, `POSTGRES_VOLUME`. Production leaves them empty.

## Set up staging's shared stacks (once)

Create through Portainer, or through GUD if it can't:

```bash
docker volume create csk-staging-postgres-data
docker network create --internal csk-staging-database
```

**DNS:** each staging host below points where its production host does.

| Host | Stack |
| --- | --- |
| `staging-s3.chalmerssangkor.se` | `storage-staging` |
| `staging-portal.chalmerssangkor.se` | `csk-hub-staging` |
| `staging-bookie.chalmerssangkor.se` | `csk-bookie-staging` |
| `staging-klokkylen.chalmerssangkor.se` | `klokkylen-staging` |
| `staging-utantill.chalmerssangkor.se` | `utantill-staging` |
| `staging.chalmerssangkor.se` | `chalmers-sangkor-staging` |

**Variables:** `scripts/generate-secrets.sh --staging` writes `.secrets/<stack>-staging.env` for
every stack below, with new secrets and the staging hosts and names already filled in
([environment.md](environment.md#staging)). Load each file into its stack; the lists below say
what the files hold, so you only fill in what's still empty.

**`postgres-staging`**, as in [setup.md](setup.md#4-how-to-create-a-stack), Compose path
`infrastructure/postgres/compose.yml`:

- `POSTGRES_VOLUME=csk-staging-postgres-data`, `DATABASE_NETWORK=csk-staging-database`
- its own `POSTGRES_ADMIN_PASSWORD`
- `DATABASES` with an entry for each app, the same database names as production, every password
  new

Its server answers as `csk-postgres` only on `csk-staging-database`, so apps need no other name.

**`storage-staging`**, Compose path `infrastructure/storage/compose.yml`:

- `S3_HOST=staging-s3.chalmerssangkor.se`, `TRAEFIK_ROUTER=storage-staging`
- its own `GARAGE_RPC_SECRET` and `GARAGE_ADMIN_TOKEN`
- `STORAGE_BUCKETS` with new keys for `chalmers-sangkor` (CORS origin
  `https://staging.chalmerssangkor.se`) and `utantill`. Its volumes belong to the stack, so they're
  separate from production's already.

## Set up each app's staging stack

Each one is a stack named `<app>-staging`, Compose path `rendered/staging/<app>/compose.yml`, no
additional paths. Bring up Hub first: the other apps sign in through it. For every app:

- `PUBLIC_HOST`: its staging host from the table above
- `DATABASE_NETWORK=csk-staging-database`, `TRAEFIK_ROUTER=<app>-staging`
- `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD`: its entry in `postgres-staging`
- every other secret new, except where the table below says otherwise
- `TRUSTED_PROXIES`, where the app has it: the same subnet as production

| Stack | What differs from production |
| --- | --- |
| `csk-hub-staging` | **Production's `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`**: the web image has the public key built in, and staging runs the same image. Staging's subscriptions live in its own database, so it only pushes to browsers that subscribed on staging. `EMAIL_MODE=log`, or SMTP to a test inbox only. |
| `csk-bookie-staging` | Hub client and issuer from staging Hub. **No `MOLLIE_LIVE_API_KEY`**, only the test key. `CHOIR_WEBSITE_URL=https://staging.chalmerssangkor.se`. SMTP empty, or a test inbox. |
| `klokkylen-staging` | Hub client and issuer from staging Hub. |
| `utantill-staging` | Hub client and issuer from staging Hub. `S3_ENDPOINT=https://staging-s3.chalmerssangkor.se` and the `utantill` key from `storage-staging`. |
| `chalmers-sangkor-staging` | `HUB_ISSUER` and client from staging Hub. `BOOKIE_URL=https://staging-bookie.chalmerssangkor.se`. `S3_ENDPOINT=https://staging-s3.chalmerssangkor.se` and the `chalmers-sangkor` key from `storage-staging`. PostHog empty. |

Staging Hub's issuer is `https://staging-portal.chalmerssangkor.se/api/auth`. Register each
staging app's OIDC client there, with the same callback path as in
[setup.md](setup.md#8-the-other-apps) on the staging host, never in production Hub.

**Check** each stack as for production, then create a test organisation and admin in staging Hub.

## Deploying to staging

Automatic. Publishing an app's release, test (`vX.Y.Z-rc.N`) or real (`vX.Y.Z`), deploys it to
staging if its version is newer than the one staging runs
([releases.md](releases.md#test-release-or-real-release)). The workflow opens the PR
`Deploy <app> <version> to staging` and merges it itself; Portainer's staging stack deploys it on
its next poll.

To put an older version back on staging, change the pins in `staging/<app>/compose.yml` by hand in
a PR: the workflow only ever moves staging forward. If the workflow couldn't merge its PR (it says
so in the run), merge that PR by hand.
