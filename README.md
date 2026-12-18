# csk-infra

Production configuration for the CSK apps on GUD's Docker host, managed through Portainer
(liamcco/csk-hub#16, liamcco/csk-hub#17). App source, Dockerfiles, migrations and release
workflows stay in each app's repository. This repository holds what actually runs: one Compose
file per stack, with images pinned by digest, plus the runbooks. Secrets never go in Git; they live
in each Portainer stack's environment variables.

```text
production/
  csk-hub/compose.yml          Hub: postgres, redis, migrate, api, web (Traefik → web)
  csk-hub/stack.env.example    the variables to set in Portainer
runbooks/
  portainer-setup.md           first-time setup: sources, the stack, DNS
  deployment.md                promote a release, roll back
```

## How a release reaches production

1. Pushing a `vX.Y.Z` tag in an app repository builds its images, pushes them to
   `ghcr.io/liamcco/<image>` and drafts a GitHub Release listing the digests.
2. A deployment PR here changes that stack's image references to the new `version@sha256:digest`.
   Note the release, migrations and anything to check afterwards.
3. Merging is the go-ahead for production. Portainer polls `main` and redeploys stacks whose
   files changed. A tag, image or published release alone changes nothing.
4. Check the site afterwards: health, sign-in and one real user journey.

See [runbooks/deployment.md](runbooks/deployment.md).

## Stacks

| Stack | Host | Images | Status |
| --- | --- | --- | --- |
| csk-hub | portal.chalmerssangkor.se | csk-hub-api, csk-hub-web | ready for the first release |
| csk-bookie | | csk-bookie-api, csk-bookie-web | release workflow in review |
| klokkylen | | klokkylen-api, klokkylen-web | release workflow in review |
| utantill | | utantill | release workflow in review |
| chalmers-sangkor | | | build needs the database at build time |

Each app keeps its own PostgreSQL inside its stack for now. The shared PostgreSQL, backups and
monitoring from liamcco/csk-hub#16 come later, under `infrastructure/`.

## Access

Anyone with write access here can change production. Keep it to trusted maintainers and review
each other's PRs. This repository is private; Portainer reads it with a read-only token.
