# Getting started

For a new maintainer. Afterwards you can read the logs, change settings and deploy.

## Only proposing a change?

To change a guide, a script or a Compose file, you need no access, keys or `.env`. Install Git, Python 3.9 or
later, Docker with Compose, [ShellCheck](https://www.shellcheck.net) and [pipx](https://pipx.pypa.io). On
macOS, that is Docker Desktop and

```bash
brew install git python shellcheck pipx
```

Clone the repository, or a fork if you can't push to it. Make your change on a branch and run the checks from
the root. CI runs them too:

```bash
scripts/validation/check-env.py            # compose.yml and stack.env.example name the same variables
scripts/validation/check-stacks.py         # every Compose file is valid
python3 scripts/secrets/check-secrets.py   # no readable secrets
shellcheck scripts/*/*.sh
pipx run ruff==0.16.9 check .              # mistakes in the Python scripts
```

If you changed a script, also run [its tests](../scripts/README.md#changing-a-script). CI checks the workflows
with [actionlint](https://github.com/rhysd/actionlint) as well.

Then open a pull request. A maintainer merges it, because **merging deploys**. You can't change values in
`secrets/` without a key, so write what should change in the pull request instead.

The rest of this page is for maintainers.

## 1. Get access

| Access | Ask | For |
| --- | --- | --- |
| Write access to this repository and the apps' | an owner of `chalmers-choir` on GitHub | merging deployments |
| A Portainer account with administrator access | GUD, who runs the server | seeing containers, changing settings |
| Member of `chalmers-choir/webmasters-active` | an owner of `chalmers-choir` | [searching the logs](observability.md#search) in Grafana |
| Admin or Webmästeriet in CSK Hub | a Hub admin | [reading test emails](mailpit.md) |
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

Docker is only needed for [checking Compose files](#only-proposing-a-change) and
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
3. Paste the token as `PORTAINER_API_KEY` in `.env`.

These are all the variables you need:

| Variable | What it is | Where it comes from |
| --- | --- | --- |
| `PORTAINER_API_KEY` | Your access token | Step 2 |
| `PORTAINER_URL` | Portainer's address | Filled in already |
| `SOPS_AGE_KEY_FILE` | The path to the key from [step 3](#3-set-up-your-key) | Filled in already. Change it if your key is somewhere else |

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
