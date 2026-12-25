# Environment variables

Which variables you need, and how to get each one. There are two kinds: a few for
[your own computer](#on-your-computer), and the settings of [the stacks on the server](#on-the-server).

**You rarely need to find a value yourself.** With [access to the secrets](secrets-cli.md#set-up-access),
`scripts/csk secrets decrypt` writes every value in use to `.secrets/`. The sources below are for setting
something up from nothing, or replacing a value. To only [propose a change](getting-started.md#only-proposing-a-change),
you need no variables at all.

## On your computer

In `.env`, copied from `.example.env` in [Getting started](getting-started.md#4-connect-to-portainer). `scripts/csk`
reads them.

| Variable | Needed for | How to get it |
| --- | --- | --- |
| `PORTAINER_URL` | `csk portainer` | The address you open Portainer on, without a path |
| `PORTAINER_API_KEY` | `csk portainer` | In Portainer, open your account → **Access tokens** and create one. GUD gives you the account |
| `SOPS_AGE_KEY_FILE` | `csk secrets` and `csk portainer` | Filled in already. It is the path to [the key you create](secrets-cli.md#set-up-access) |

## On the server

Each stack lists its variables in `stack.env.example`, with comments on what each value means. The tables
here say which ones you need and who or what provides them. *Script* is `scripts/secrets/generate-secrets.py`,
which creates what is missing and keeps what exists. For staging and dev, add `--staging` or `--dev`.

### Required

Without one of these, the stack doesn't deploy.

| Stack | Variables | How to get them |
| --- | --- | --- |
| Every app | `PUBLIC_HOST` | Filled in already |
| Every app but CSK Ops | `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Script. It gives `postgres` and `storage` the same values |
| Every app but CSK Ops | `S3_ENDPOINT` | Filled in already |
| `csk-hub`, `csk-bookie`, `klokkylen` | `TRUSTED_PROXIES` | In Portainer, **Networks** → `traefik_proxy` → IPv4 subnet. The same in every environment |
| `csk-hub` | `BETTER_AUTH_SECRET`, `MESSAGE_ENCRYPTION_KEYS` | Script. [Never lose or empty the message key](credentials.md#hubs-message-key) |
| `csk-ops` | `COOKIE_SECRET` | Script |
| `csk-ops` | `HUB_ISSUER` | Filled in already |
| `csk-ops` | `HUB_CLIENT_ID`, `HUB_CLIENT_SECRET` | [`wizard-hub-clients.sh`](credentials.md#hub-sign-in-clients), as an admin in Hub |
| `postgres` | `POSTGRES_ADMIN_PASSWORD` | Script |
| `storage` | `S3_HOST` | Filled in already |
| `storage` | `GARAGE_RPC_SECRET`, `GARAGE_ADMIN_TOKEN` | Script |
| `observability` | `GRAFANA_HOST` | Filled in already |
| `observability` | `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_SECRET_KEY` | Script |
| `mailpit` | `MAILPIT_HOST`, `MAILPIT_HUB_ISSUER` | Filled in already |
| `mailpit` | `MAILPIT_PASSWORD`, `MAILPIT_COOKIE_SECRET` | Script |
| `mailpit` | `MAILPIT_HUB_CLIENT_ID`, `MAILPIT_HUB_CLIENT_SECRET` | `wizard-hub-clients.sh` |

The apps can't use the database or file storage without `DATABASES` in `postgres` and `STORAGE_BUCKETS` in
`storage`. The script builds both from the apps' files, so don't write them by hand.

On staging and dev, the script also fills in `DATABASE_NETWORK`, `TRAEFIK_ROUTER` and `POSTGRES_VOLUME`, which
keep them apart from production. In production they are empty.

### Optional

Without these the stack runs, with the feature turned off.

| Feature | Variables | How to get them |
| --- | --- | --- |
| Hub sign-in in Bookie, Klokkylen, Utantill, the website and Grafana | the names ending in `HUB_ISSUER`, `CLIENT_ID` and `CLIENT_SECRET` | `wizard-hub-clients.sh`. The other secrets that Klokkylen needs for it come from the script |
| Push notifications in Hub | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | Script |
| Email, payments and visitor statistics | `SMTP_*`, `MOLLIE_*`, `POSTHOG_*` and `NEXT_PUBLIC_POSTHOG_KEY` | [The choir's accounts](credentials.md#from-outside) |

Settings that aren't listed here, such as contact addresses, have a working default.

GitHub has a few settings of its own, for [starting deployments](credentials.md#github).

## Change one

See [Change a setting or secret](environment.md), or
[add or remove a variable](environment.md#adding-changing-or-removing-a-variable).
