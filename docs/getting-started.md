# Getting started

For a new maintainer. Afterwards you can read the logs, change settings and deploy.

## 1. Get access

| Access | Ask | For |
| --- | --- | --- |
| Write access to this repository and the apps' | an owner of `chalmers-choir` on GitHub | merging deployments |
| A Portainer account with administrator access | GUD, who runs the server | seeing containers, changing settings |
| Admin or Webmästeriet in CSK Hub | a Hub admin | [searching the logs](observability.md#search) in Grafana, and the [database page](database-browser.md) |
| Your age key added to this repository | another maintainer, in step 3 | reading and changing secrets |

Write access here is access to production, because merging deploys. Your age key opens the secrets of
every environment.

## 2. Install the tools

You need Git, [GitHub CLI](https://cli.github.com), Python 3.9 or later, `jq`,
[SOPS](https://github.com/getsops/sops) 3.13.3 and [age](https://github.com/FiloSottile/age) 1.4 or later.
On macOS:

```bash
brew install git gh jq sops age
gh auth login
gh repo clone chalmers-choir/csk-infra
cd csk-infra
```

Docker is only needed for [checking Compose files](emergency.md#checks) and
[setting up dev](dev.md#set-up-dev).

## 3. Set up your key

Secrets are in this repository, encrypted for each maintainer's key. Follow
[Set up access](secrets-cli.md#set-up-access) to create yours and have it added.

## 4. Connect to Portainer

1. Copy the template. Git ignores `.env`.

   ```bash
   cp -n .example.env .env
   chmod 600 .env
   ```

2. In Portainer, open your account menu → **Access tokens** and create one.
3. Fill in `.env`: Portainer's address in `PORTAINER_URL`, such as `https://portainer.example.org`, and
   the token in `PORTAINER_API_KEY`.

Load the file in each new terminal before you use `scripts/csk`:

```bash
set -a && source .env && set +a
```

## 5. Check that it works

```bash
scripts/csk secrets decrypt
scripts/csk portainer plan staging csk-hub-staging
```

The first command writes the settings of every stack to `.secrets/`, which Git ignores. The second
compares one stack with Portainer and changes nothing. If the first one stops, see
[what it says](secrets-cli.md#restore-the-files).

`.secrets/` holds production's passwords as plain text. Keep it out of synced folders and backups, and
never paste values into an issue or a pull request.

## Next

Read the [architecture](architecture.md), then keep [the documentation's start page](README.md) at hand.
