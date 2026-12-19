# Documentation

Each document has one job. If you're looking for something, the table says where it lives; if
you're writing something, put it where its job is, and link to it from elsewhere rather than
repeating it. For what the setup is and why, read the [repository README](../README.md) first.

| Document | Its job | Read it when |
| --- | --- | --- |
| [setup.md](setup.md) | Building production from nothing, in order: what others provide, secrets, Portainer, the shared stacks, Hub, the other apps. | You set up a new host, replace the old one, or add a new app. |
| [releases.md](releases.md) | How a change gets from an app's repository to production: release, deployment PR, merge, checks, rollback. Who does each step, and what the shared workflows in `chalmers-choir/.github` do. | You release an app, review a deployment PR, or a deployment goes wrong. |
| [credentials.md](credentials.md) | Every password, key and token: what it's for, where it lives, how to create it and how to renew it. | You set up, a token expires, someone leaves, or you rotate a secret. |
| [postgres.md](postgres.md) | Operating the shared PostgreSQL server: databases and roles, adding an app, connecting by hand, upgrades, outages, backups. | You give an app a database, change a database password, or plan an upgrade. |
| [storage.md](storage.md) | Operating the shared object storage: buckets and keys, connecting an app, CORS, Garage's CLI, backups. | You give an app a bucket, an upload fails, or you rotate a key. |
| [emergency.md](emergency.md) | Releasing and deploying from your own machine when GitHub Actions can't: the script for each workflow step. | Actions is down or out of minutes, or a deploy didn't run. |
| [staging.md](staging.md) | How staging is laid out (base file plus pins per environment), moving the production stacks to it, and setting up staging's PostgreSQL, storage and apps. | You set up staging, add an app to it, or deploy to it by hand. |

The [scripts README](../scripts/README.md) explains `generate-secrets.sh`.

## What goes where

- **Steps you do once, in order,** go in setup.md. A service's document explains how it works and
  how to change it later; setup.md says when to do its first-time steps.
- **Anything about shipping a change** goes in releases.md, including the workflows in each app
  repository, this repository's `propose-deployment.yml` and `chalmers-choir/.github`.
- **A secret's lifecycle** goes in credentials.md. A service's document may explain what a
  secret does there, and links to credentials.md for creating and renewing it.
- **Why something is set up the way it is** goes in the repository README's *How it's set up*.
- **One stack's details** (its services, variables and their meaning) go in that stack's
  `compose.yml` header and `stack.env.example`, not here.
