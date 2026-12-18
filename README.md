# csk-infra

Production configuration for the CSK apps on GUD's Docker host, managed through Portainer
(liamcco/csk-hub#16, liamcco/csk-hub#17). App source, Dockerfiles, migrations and release
workflows stay in each app's repository. This repository holds what actually runs: one Compose
file per stack, with images pinned by digest, plus the runbooks. Secrets never go in Git; they live
in each Portainer stack's environment variables.

```text
production/
  <stack>/compose.yml          one stack per app, plus storage; images pinned by digest
  <stack>/stack.env.example    every variable the stack reads, required ones first
runbooks/
  portainer-setup.md           first-time setup: Git source, public images, stacks, DNS, variables
  storage.md                   object storage: setup, buckets per app, connecting Sångkör
  deployment.md                promote a release, roll back
docs/adr/                      decisions, such as object storage (ADR 1) and public images (ADR 2)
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
| csk-hub | portal.chalmerssangkor.se | csk-hub-api, csk-hub-web | v0.1.1 pinned |
| csk-bookie | bookie.chalmerssangkor.se | csk-bookie-api, csk-bookie-web | v0.0.2 pinned |
| klokkylen | klokkylen.chalmerssangkor.se | klokkylen-api, klokkylen-web | v0.1.1 pinned |
| utantill | utantill.chalmerssangkor.se | utantill | v0.0.2 pinned |
| storage | s3.chalmerssangkor.se | dxflrs/garage (S3 for every app; [ADR 1](docs/adr/0001-object-storage.md), [runbook](runbooks/storage.md)) | not deployed |
| chalmers-sangkor | chalmerssangkor.se (still on Vercel) | chalmers-sangkor (builds on first start) | v0.0.2 pinned |

Each app gets its own Portainer stack and Compose file here, its own `PUBLIC_HOST`, and a
Traefik router name of its own. Point each hostname at the Docker host with a CNAME to
`portainer.chs.se`. Apps that store files use buckets on the `storage` stack, so deploy that first
([storage.md](runbooks/storage.md)).

Images are accepted from `ghcr.io/liamcco`, `ghcr.io/herr-ek` and `ghcr.io/chalmers-choir`.
Every image is public and Portainer pulls without credentials
([ADR 2](docs/adr/0002-public-app-images.md)). GHCR packages start private even when the
repository is public, so make each new package public after its first release; the deployment PR
flags one that isn't ([deployment.md](runbooks/deployment.md#a-new-image)).

Each app keeps its own PostgreSQL inside its stack for now. The shared PostgreSQL, backups and
monitoring from liamcco/csk-hub#16 come later, under `infrastructure/`.

## Access

Anyone with write access here can change production: merging to `main` deploys. Keep write
access to trusted maintainers and review each other's PRs. A ruleset on `main` can enforce that,
because the repository is public.

This repository is public, so **never commit a secret**: passwords, keys and tokens go in the
Portainer stack's environment variables. The gitignored `.secrets/` folder is for generated values
on your own machine. Pinned versions and hostnames are visible to anyone.
