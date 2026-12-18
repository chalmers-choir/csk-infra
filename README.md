# csk-infra

Production configuration for the CSK apps on GUD's Docker host, managed through Portainer
(liamcco/csk-hub#16). App source, Dockerfiles, migrations and release workflows stay in each
app's repository. This repository holds what actually runs, plus the runbooks.

```text
infrastructure/<stack>/   shared services every app uses (PostgreSQL, object storage)
production/<stack>/       one folder per app
runbooks/                 how to set up, deploy and operate them
docs/adr/                 why things are the way they are
```

**Every stack is a folder, and the folder is the source of truth.** Its `compose.yml` pins the
images by digest, so it says which version runs. Its `stack.env.example` lists every variable the
stack reads, including its hostname (`PUBLIC_HOST`): values with a default are optional, an empty
one is yours to fill in. Each folder is its own Portainer stack. Deploy the ones under
`infrastructure/` before the apps.

## How a release reaches production

Publishing an app's GitHub Release opens a deployment PR here that pins its new images. Merging
that PR is what deploys: Portainer polls `main` and redeploys the stacks whose files changed. See
[runbooks/deployment.md](runbooks/deployment.md). To set everything up on a new host, every
account and token included, follow [runbooks/from-scratch.md](runbooks/from-scratch.md).

## Logs

In Portainer, **Containers →** the container **→ Logs**. Every service rotates its logs (the
`x-logging` anchor at the top of each Compose file), keeping about 50 MB per container. Copy what
you need when investigating; older lines are gone.

## Access

Anyone with write access here can change production: merging to `main` deploys. Keep write
access to trusted maintainers and review each other's PRs. A ruleset on `main` can enforce that,
because the repository is public.

This repository is public, so **never commit a secret**: passwords, keys and tokens go in the
Portainer stack's environment variables. The gitignored `.secrets/` folder is for generated values
on your own machine. Pinned versions and hostnames are visible to anyone.
