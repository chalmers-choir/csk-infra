# csk-infra

What runs in production for the CSK apps, and how to operate it. The apps (CSK Hub, Bookie,
Klokkylen, Utantill and the Chalmers Sångkör website) run as Docker stacks on GUD's Docker host,
managed through Portainer. App source, Dockerfiles, migrations and release workflows stay in each
app's repository; this repository holds the production configuration and the documentation for
running it.

[Shared dev](docs/dev.md) deploys selected PRs for all five apps through the `dev` branch and one Portainer GitOps webhook per app.

**Merging to `main` deploys.** Portainer polls this repository and redeploys any stack whose files
changed.

## Local operator settings

Run `cp -n .example.env .env` and fill in the Portainer credentials in `.env`.
Check the age key path against the [secrets CLI setup](docs/secrets-cli.md).
The Portainer wizard reads credentials from `.env`. For `scripts/csk`, export the
settings in your shell with `set -a && source .env && set +a`.

## What's in this repository

```text
infrastructure/              shared services, deployed before any app
  postgres/                  one PostgreSQL 17 server: a database and roles per app
  storage/                   Garage, an S3-compatible object store: a bucket per app
  observability/             Alloy, Loki and Grafana: collects and searches logs, one for every environment
base/                        one stack per app, shared by production and staging
  csk-hub/                   CSK Hub: web, API, migrate, Redis
  csk-bookie/                Bookie: web, API, migrate
  klokkylen/                 Klokkylen: web, API, migrate
  utantill/                  Utantill: app, migrate
  chalmers-sangkor/          the choir's website: app, migrate
production/<app>/            production's image pins for each app (docs/staging.md)
staging/<app>/               staging's image pins and memory caps for each app
docs/                        how to set up, release and operate it (start at docs/README.md)
scripts/                     generate-secrets.sh, setup wizards, checks (scripts/README.md)
.github/workflows/
  propose-deployment.yml     deploys an app's new release to staging, and opens its production PR
  checks.yml                 on every PR: compose files valid and matching their examples, scripts lint-free
                             (each workflow is a thin wrapper around scripts/: docs/emergency.md)
```

**Every stack is a folder, and the folder is the source of truth.** Each holds:

- `compose.yml`, the Compose file Portainer runs. It pins each image by digest, so it says exactly
  which version runs, and its header comment explains the stack's services and start order.
- `stack.env.example`, every variable the stack reads, including its hostname (`PUBLIC_HOST`).
  Values with a default are optional; an empty one is yours to fill in, and its comment says
  where it comes from. SOPS protects the values in Git. Portainer receives them at deployment.

## Setup wizards

Follow [setup](docs/setup.md) for the order and prerequisites. Run each wizard from a terminal.

- [Check GHCR image visibility](scripts/README.md#wizard-ghcrsh)
- [Create or renew the deployment token](scripts/README.md#wizard-infra-tokensh)
- [Register Hub clients](scripts/README.md#wizard-hub-clientssh)
- [Create a Portainer stack, configure DNS and check deployment](scripts/README.md#wizard-portainer-stacksh)

## How it's set up

```text
browser ── HTTPS ──▶ Traefik (GUD's) ──▶ each app's web container ──▶ its API
                                                                       │
                       csk-database network ◀──────────────────────────┤
                       PostgreSQL: csk_hub, csk_bookie, …              │
                                                                       │
                      https://s3.chalmerssangkor.se (through Traefik) ◀┘
                      Garage: a bucket per app
```

- **The host is GUD's.** GUD runs Docker, Portainer and Traefik. Traefik terminates HTTPS on the
  external `traefik_proxy` network and routes each hostname to its stack by Docker labels. Each
  app has its own `PUBLIC_HOST` and Traefik router name. DNS for each hostname points at
  `portainer.chs.se`.
- **Portainer deploys from Git.** Each stack is created once from this repository's `main` and
  polls it every five minutes. Images are pinned by digest, so a new release is always a new
  commit here, reviewed in a PR. Nothing deploys from a tag, a moving image tag or a published
  release alone.
- **Images come from GHCR** (`ghcr.io/<owner>/<image>`), built by each app's release workflow.
  Every image is public, so Portainer pulls without a registry login and no token has to be
  owned or renewed. GHCR makes a new package private, so a new image is made public once on
  GitHub (the package's **Package settings → Change visibility**) before its first deploy.
- **One PostgreSQL server for every app**, with a database per app (`csk_<app>`) and two roles
  each: an owner that runs migrations, and `<database>_app`, which the running app uses to read
  and write rows but not change the schema. Databases and roles are declared in the postgres
  stack's `DATABASES` and created by its `provision` job. One server means one thing to back up,
  upgrade and monitor; the cost is that an outage or major upgrade stops every app at once, and
  isolation rests on roles rather than separate servers. Apps reach it as `csk-postgres` on the
  internal `csk-database` network; no port is published.
- **Every app stack starts the same way:** `migrate` waits for the shared server (Compose
  can't depend on another stack), applies migrations as the owner role and exits, and
  only then does the app start, as the app role. A failed migration stops the deploy before the
  app runs on a half-migrated schema.
- **What every app image provides,** so the base files and checks need no special cases. Each
  app keeps its own code for these; the contract is what's shared:
  - Bun, which `migrate`'s wait for PostgreSQL runs on.
  - `bun run db:migrate`: applies pending migrations with `DATABASE_URL` (csk-hub: `POSTGRES_URL`)
    and exits. `scripts/check-stacks.sh` checks that every `migrate` runs it.
  - `GET /api/health`: 200 with `{"status":"ok","version":"<version>"}` once the app's database
    answers, 503 with `"status":"unavailable"` before, never cached and never behind sign-in.
    `version` comes from the `APP_VERSION` build argument, which the shared release workflow sets
    to the release's version. The containers' healthchecks and the post-deploy check use it.
- **One S3-compatible store for files**, Garage, with a bucket and an access key per app. Objects
  are private: apps check access and hand out short-lived presigned URLs, and browsers upload
  directly with presigned PUTs. Apps use the standard S3 clients, so moving to another S3 service
  later changes only configuration. Garage keeps one copy of each object.
- **Redis stays inside the stack that uses it** (today only csk-hub). It holds realtime and
  session-style state, not data worth sharing or centralising.
- **Logs** stay in Docker: in Portainer, **Containers →** the container **→ Logs**. Every service
  rotates them (the `x-logging` anchor in each Compose file), keeping about 50 MB per container.
  The `observability` stack collects and searches them, for the stacks that send theirs to it
  ([observability.md](docs/observability.md)).
- **Each deployment is checked:** the *Check deployment* workflow waits until the stack serves the
  release its pins file names, loads the front page, and comments the result on the PR that
  deployed it ([releases.md](docs/releases.md#the-flow)).
- **Not yet in place:** backups (the PostgreSQL volume and Garage's volumes are the only copy) and
  monitoring. [docs/postgres.md](docs/postgres.md#backups-next-step) describes the plan.

## Access and secrets

Anyone with write access here can change production: merging to `main` deploys. Keep write
access to trusted maintainers and review each other's PRs. A ruleset on `main` can enforce that,
because the repository is public.

Keep plaintext in gitignored `.secrets/`. Follow the [SOPS guide](docs/secrets-cli.md)
to encrypt, review and commit stack files, then deploy with Portainer plan/apply.
Pinned versions and hostnames are
visible to anyone. How variables flow from here to Portainer is in
[docs/environment.md](docs/environment.md); every credential is listed in
[docs/credentials.md](docs/credentials.md).
