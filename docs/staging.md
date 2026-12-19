# Staging

Staging runs an app's releases on GUD's host before production gets them, with resources of its
own: its own PostgreSQL, hostnames and secrets. It shares only the host and GUD's Traefik with
production. The plan for every app is [issue 24](https://github.com/chalmers-choir/csk-infra/issues/24); CSK Hub comes first, because the other apps sign
in through it.

## How a stack is split

An app with staging keeps one Compose file for both environments and a small pins file per
environment:

```text
base/<app>/compose.yml        services, networks, health checks, labels; no image references
base/<app>/stack.env.example  the variables, for both environments
production/<app>/compose.yml  production's image pins
staging/<app>/compose.yml     staging's image pins, plus a memory cap on each service
```

Each Portainer stack uses `base/<app>/compose.yml` as its **Compose path** and its environment's
pins file as an **Additional path**; Compose merges them. CI renders the base file with each pins
file, so a broken merge fails in the PR.

Names that would collide between the two environments are variables whose default is
production's: `DATABASE_NETWORK` (the database network) and `TRAEFIK_ROUTER` (the router name on
GUD's Traefik). Production leaves them empty.

## Move an existing production stack to base + pins

Merging the split changes the file the production stack points at, and Portainer's next poll
would redeploy it with only the pins file. So:

1. In Portainer, open the app's stack and turn **GitOps updates** off.
2. Merge the PR.
3. Edit the stack: **Compose path** `base/<app>/compose.yml`, **Additional paths**
   `production/<app>/compose.yml`. Keep the environment variables as they are.
4. **Pull and redeploy**, check the containers as after a release, then turn GitOps updates back on.

The rendered stack is the same as before, so nothing restarts for any other reason.

## Set up staging's PostgreSQL (once)

On the host, through GUD if Portainer can't:

```bash
docker volume create csk-staging-postgres-data
docker network create --internal csk-staging-database
```

Then a stack named `postgres-staging`, as in [setup.md](setup.md#4-how-to-create-a-stack), Compose
path `infrastructure/postgres/compose.yml`, with:

- `POSTGRES_VOLUME=csk-staging-postgres-data`, `DATABASE_NETWORK=csk-staging-database`
- its own `POSTGRES_ADMIN_PASSWORD`
- `DATABASES` with an entry for each app staging runs, such as `csk_hub,<owner>,<app>`, every
  password new (`openssl rand -hex 32`)

Its server answers as `csk-postgres` only on `csk-staging-database`, so apps need no other name.

## Set up Hub's staging stack

1. **DNS:** `staging-portal.chalmerssangkor.se`, pointing where `portal.chalmerssangkor.se` does.
2. **The `csk-hub-staging` stack:** Compose path `base/csk-hub/compose.yml`, additional path
   `staging/csk-hub/compose.yml`. Variables, per `base/csk-hub/stack.env.example`:
   - `PUBLIC_HOST=staging-portal.chalmerssangkor.se`
   - `DATABASE_NETWORK=csk-staging-database`, `TRAEFIK_ROUTER=csk_hub_staging`
   - `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD`: the `csk_hub` entry in `postgres-staging`
   - a new `BETTER_AUTH_SECRET`
   - **production's `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`.** The web image has the public key
     built in, and staging runs the same image. Staging's subscriptions live in its own database,
     so it can only push to browsers that subscribed on staging.
   - `TRUSTED_PROXIES`: the same subnet as production
   - `EMAIL_MODE=log`, or SMTP to a test inbox only. Staging never emails members.
3. **Check** as for production ([setup.md](setup.md#7-csk-hub)), then create a test organisation
   and admin. Staging holds seed and test data only, never a copy of production's.

Apps in staging register their OIDC clients in staging Hub, never in production Hub.

## Deploying to staging

Until the deploy workflows learn the staging rule ([issue 24](https://github.com/chalmers-choir/csk-infra/issues/24)), update the pins in
`staging/<app>/compose.yml` by hand in a PR. A test release (`vX.Y.Z-rc.N`) publishes images like
a real one; its draft GitHub Release lists the pinned references.
