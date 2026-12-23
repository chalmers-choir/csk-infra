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
```

Each Portainer stack uses `base/<app>/compose.yml` as its **Compose path** and its environment's
pins file as an **Additional path**; Compose merges them. Keep that order: the pins file must come second to
override the base file's placeholder images. Portainer checks each file on its own before merging,
which is why the base file names an image at all (`<image>:unpinned`, a tag that's never
published, so a stack missing its pins file fails to pull instead of running something). CI renders the base file with each pins
file, so a broken merge fails in the PR.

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
([environment.md](environment.md#staging)). For existing stacks, recover files before generating.
Use [SOPS and Portainer plan/apply](secrets-cli.md) with `staging`. The lists below say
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
- `STORAGE_BUCKETS` with separate staging keys for all five apps. Each bucket allows
  only its app's staging origin. Its volumes belong to the stack, so they're
  separate from production's already.

## Set up each app's staging stack

Each one is a stack named `<app>-staging`, Compose path `base/<app>/compose.yml`, additional path
`staging/<app>/compose.yml`. Bring up Hub first: the other apps sign in through it. For every app:

- `PUBLIC_HOST`: its staging host from the table above
- `DATABASE_NETWORK=csk-staging-database`, `TRAEFIK_ROUTER=<app>-staging`
- `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD`: its entry in `postgres-staging`
- `S3_ENDPOINT=https://staging-s3.chalmerssangkor.se` and the app's key from `storage-staging`
- every other secret new, except where the table below says otherwise
- `TRUSTED_PROXIES`, where the app has it: the same subnet as production

| Stack | What differs from production |
| --- | --- |
| `csk-hub-staging` | Its own VAPID pair, generated like its other secrets. `EMAIL_MODE=log`, or SMTP to a test inbox only. Its pins file sets `CHOIR_WEBSITE_URL` to staging's website. |
| `csk-bookie-staging` | Hub client and issuer from staging Hub. **No `MOLLIE_LIVE_API_KEY`**, only the test key. `CHOIR_WEBSITE_URL=https://staging.chalmerssangkor.se`. SMTP empty, or a test inbox. |
| `klokkylen-staging` | Hub client and issuer from staging Hub. |
| `utantill-staging` | Hub client and issuer from staging Hub. `S3_ENDPOINT=https://staging-s3.chalmerssangkor.se` and the `utantill` key from `storage-staging`. |
| `chalmers-sangkor-staging` | `HUB_ISSUER` and client from staging Hub. `BOOKIE_URL=https://staging-bookie.chalmerssangkor.se`. `S3_ENDPOINT=https://staging-s3.chalmerssangkor.se` and the `chalmers-sangkor` key from `storage-staging`. PostHog empty. |

Staging Hub's issuer is `https://staging-portal.chalmerssangkor.se/api/auth`. Register each
staging app's OIDC client there, with the same callback path as in
[setup.md](setup.md#8-the-other-apps) on the staging host, never in production Hub:
`scripts/wizard-hub-clients.sh --staging` walks you through them. Then run
`scripts/csk secrets encrypt staging`, review, commit and push before planning each stack.

After merging the pins and encrypted files, run `scripts/wizard-ghcr.sh`, then
`scripts/wizard-portainer-stack.sh` and choose **staging** for each new stack.
If you deferred the DNS and TLS check, run `scripts/check-deployment.sh staging <app>`
using the app name without the `-staging` suffix.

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

## Release verification

Each overlay assigns ENVIRONMENT at runtime. Hub 0.5 rejects staging, so its
first automated VERSION upgrade writes this override together with its image pins.
Run scripts/check-deployment.sh staging APP to reproduce health and web checks.
See [deployment policy](deployment-policy.md) for the additional promotion gates.
