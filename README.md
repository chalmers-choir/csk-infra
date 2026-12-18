# csk-infra

Production configuration for the CSK apps on GUD's Docker host, managed through Portainer
(liamcco/csk-hub#16, liamcco/csk-hub#17). App source, Dockerfiles, migrations and release
workflows stay in each app's repository. This repository holds what actually runs: one Compose
file per stack, with images pinned by digest, plus the runbooks. Secrets never go in Git; they live
in each Portainer stack's environment variables.

```text
infrastructure/
  postgres/                    the shared PostgreSQL every app uses
  storage/                     the shared S3-compatible object storage
  <stack>/                     same layout as an app stack: compose.yml, stack.env.example
production/
  <stack>/compose.yml          one stack per app; images pinned by digest
  <stack>/stack.env.example    every variable the stack reads, required ones first
runbooks/
  portainer-setup.md           first-time setup: Git source, registry, stacks, DNS, variables
  postgres.md                  the shared PostgreSQL: setup, a database per app, cutover
  storage.md                   object storage: setup, buckets per app, connecting Sångkör
  deployment.md                promote a release, roll back
docs/adr/                      decisions: object storage (ADR 1), the registry login (ADR 2),
                               the shared PostgreSQL (ADR 3)
```

Each stack's `stack.env.example` lists every variable its Compose file reads. Values with a
default there are optional; an empty value is something you must fill in, except where a comment
says it's optional. Compare them with your `.secrets/` files when a stack changes.

## How a release reaches production

1. Pushing a `vX.Y.Z` tag in an app repository builds its images, pushes them to
   `ghcr.io/<owner>/<image>` and drafts a GitHub Release listing the digests. The shared release
   workflows live in [chalmers-choir/.github](https://github.com/chalmers-choir/.github).
2. Publishing the release opens a deployment PR here automatically. The PR changes that stack's
   image references to the new `version@sha256:digest` and flags migrations
   ([propose-deployment.yml](.github/workflows/propose-deployment.yml)).
3. Merging is the go-ahead for production. Portainer polls `main` and redeploys stacks whose
   files changed. A tag, image or published release alone changes nothing.
4. Check the site afterwards: health, sign-in and one real user journey.

See [runbooks/deployment.md](runbooks/deployment.md).

## Stacks

| Stack | Host | Images | Status |
| --- | --- | --- | --- |
| postgres | none (network `csk-database`) | postgres:17-alpine, a database per app ([ADR 3](docs/adr/0003-shared-postgres.md), [runbook](runbooks/postgres.md)) | not deployed |
| storage | s3.chalmerssangkor.se | dxflrs/garage (S3 for every app; [ADR 1](docs/adr/0001-object-storage.md), [runbook](runbooks/storage.md)) | not deployed |
| csk-hub | portal.chalmerssangkor.se | csk-hub-api, csk-hub-web | v0.1.1 pinned |
| csk-bookie | bookie.chalmerssangkor.se | csk-bookie-api, csk-bookie-web | v0.0.2 pinned |
| klokkylen | klokkylen.chalmerssangkor.se | klokkylen-api, klokkylen-web | v0.1.1 pinned |
| utantill | utantill.chalmerssangkor.se | utantill | v0.0.2 pinned |
| chalmers-sangkor | chalmerssangkor.se (still on Vercel) | chalmers-sangkor (builds on first start) | v0.0.2 pinned |

Each app gets its own Portainer stack and Compose file here, its own `PUBLIC_HOST`, and a
Traefik router name of its own. Point each hostname at the Docker host with a CNAME to
`portainer.chs.se`.

The shared stacks under `infrastructure/` come first, then the apps. Each is its own Portainer
stack:

1. `postgres`: every app keeps its data in its own database there ([postgres.md](runbooks/postgres.md)).
2. `storage`: apps that store files use a bucket there ([storage.md](runbooks/storage.md)).
3. The app stacks under `production/`.

Logs: in Portainer, **Containers →** the container **→ Logs**. Every service rotates its logs
(the `x-logging` anchor at the top of each Compose file), so each container keeps about 50 MB:
five files of 10 MB. Older lines are gone; copy what you need when investigating.

Images are accepted from `ghcr.io/liamcco`, `ghcr.io/herr-ek` and `ghcr.io/chalmers-choir`.
GHCR packages start private even when the repository is public, and they stay that way: Portainer
pulls every image with a registry token ([ADR 2](docs/adr/0002-portainer-registry-login.md),
[portainer-setup.md](runbooks/portainer-setup.md#2-add-the-ghcr-registry)).

The apps share one PostgreSQL server, with a database and roles of their own each
([ADR 3](docs/adr/0003-shared-postgres.md)). Backups and monitoring from liamcco/csk-hub#16 come
later, under `infrastructure/`.

## Access

Anyone with write access here can change production: merging to `main` deploys. Keep write
access to trusted maintainers and review each other's PRs. A ruleset on `main` can enforce that,
because the repository is public.

This repository is public, so **never commit a secret**: passwords, keys and tokens go in the
Portainer stack's environment variables. The gitignored `.secrets/` folder is for generated values
on your own machine. Pinned versions and hostnames are visible to anyone.
