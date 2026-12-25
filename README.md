# csk-infra

Runs the CSK apps: CSK Hub, Bookie, Klokkylen, Utantill and the Chalmers Sångkör website. This
repository says which version of each app runs in production, staging and dev, with which settings,
and holds the guides for operating them. The apps' own code lives in their own repositories.

> [!WARNING]
> **Merging to `main` deploys.** Portainer reads this repository every five minutes and redeploys
> the stacks whose files changed.

## Where to go

| I want to | Go to |
| --- | --- |
| Propose a change, without access to the server | [Only proposing a change?](docs/getting-started.md#only-proposing-a-change) |
| Get access and set up my computer | [Getting started](docs/getting-started.md) |
| Know which environment variables are needed | [Environment variables](docs/variables.md) |
| Deploy a release, or roll one back | [Deploy a release](docs/releases.md) |
| Change a setting or a secret | [Change a setting or secret](docs/environment.md) |
| Fix something that is broken | [Troubleshooting](docs/troubleshooting.md) |
| Understand how it fits together | [Architecture](docs/architecture.md) |
| Do anything else | [All documentation](docs/README.md) |

## What's in this repository

```text
base/<app>/            each app's stack: services, networks and variables, for every environment
production/<app>/      the versions production runs, and memory limits
staging/<app>/         the versions staging runs, and memory limits
dev/<app>/             the first versions for dev. The `dev` branch has the current ones
infrastructure/<name>/ shared stacks: PostgreSQL, file storage, logs and test emails
secrets/<environment>/ every stack's settings, encrypted
scripts/               the commands the guides use
docs/                  the guides
```

The apps' shared conventions, such as how they are released and which settings they read, are in
[chalmers-choir/.github](https://github.com/chalmers-choir/.github).
