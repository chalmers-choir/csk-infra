# Credentials

Every password, key and token: what it is for, where it comes from and how to renew it. The steps for
changing one that belongs to a stack are in [Change a setting or secret](environment.md).

Note owners and expiry dates somewhere private, not here.

## Generated secrets

`scripts/secrets/generate-secrets.py` creates these, and they never expire.
[Rotate them](environment.md#rotate-a-generated-secret) if someone who shouldn't have them might.

| Secret | Stack | When you rotate it |
| --- | --- | --- |
| `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD` | each app, and `postgres` | The app can't reach its database until both stacks are updated |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | each app, and `storage` | Empty both. [Delete the old key](storage.md#replace-a-key) afterwards |
| `POSTGRES_ADMIN_PASSWORD` | `postgres` | [Change it in PostgreSQL first](postgres.md#change-the-administrators-password) |
| `GARAGE_RPC_SECRET`, `GARAGE_ADMIN_TOKEN` | `storage` | File storage restarts |
| `BETTER_AUTH_SECRET` | `csk-hub` | Everyone is signed out |
| `MESSAGE_ENCRYPTION_KEYS` | `csk-hub` | **Never empty it.** [Put a new key before the old one](#hubs-message-key) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | `csk-hub` | Empty both. Everyone must turn on push notifications again |
| `KLOKKYLEN_COOKIE_SECRET` (runtime `COOKIE_SECRET`), `KLOKKYLEN_HUB_TOKEN_KEY` | `klokkylen` | A new cookie or token key signs members out |
| `COOKIE_SECRET` | `csk-bookie`, `utantill`, `chalmers-sangkor`, `csk-ops` | Existing authentication cookies become invalid |
| `MAILPIT_COOKIE_SECRET` | `mailpit` | Everyone signs in with GitHub again |
| `BROWSER_PASSWORD` | matching `postgres` only | Use the new password for manual Gateway connections |
| `GATEWAY_PASSWORD`, `GATEWAY_COOKIE_SECRET` | `drizzle-gateway` | Users must enter the new password or sign in again |
| `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_SECRET_KEY` | `observability` | [Follow the log guide](observability.md#who-can-read-and-write) instead |

### Hub's message key

`MESSAGE_ENCRYPTION_KEYS` encrypts the Messages between members. **If it is lost, they can never be read
again**, not even from a database backup. Its encrypted copy in `secrets/` can be opened only with a
maintainer's age key, so also keep production's value in a password manager. Don't keep it together with
database backups.

To rotate it, [change the value](environment.md#change-a-value) to a new key from `openssl rand -hex 32`, a
comma, and then the old value. New Messages use the first key, and the old key still opens the older ones.
Update the copy in the password manager too.

## Application cookie keys

The generator creates a distinct application cookie key per app and environment. Keep it separate
from the OIDC client secret and any token-encryption key. Before deploying an application that
adopts the shared sign-in package, generate the new settings, encrypt/commit them and use the
[Portainer plan/apply procedure](environment.md#change-a-value). Review the plan: only the intended
app's cookie key should be newly set. Existing Klokkylen and Ops keys are retained. Do not rotate the
Hub client secret or copy a cookie key between environments. The app's existing version can run with
the additional variable before the adoption release.

## Hub sign-in clients

The other apps and CSK Ops sign in through Hub, each with its own client. Create them with

```bash
scripts/setup/wizard-hub-clients.sh
```

or with `--staging` or `--dev` for those Hubs. You need to be an admin in that Hub, and to have
[restored the files](secrets-cli.md#restore-the-files). For one app at a time, the script shows what to
fill in under **Admin → OIDC clients** and saves the ID and secret in `.secrets/`. It skips apps
that already have a client. Afterwards, [encrypt, merge and send them](environment.md#change-a-value) for each app
you changed.

| App | Callback | Can read | Access control |
| --- | --- | --- | --- |
| Utantill | `/api/auth/callback` | nothing | Utantill |
| Klokkylen | `/api/auth/callback` | Basic profile | Klokkylen |
| Bookie | `/api/staff/hub/callback` | Basic profile | Bookie |
| Website | `/api/admin/oidc/callback/`, with the last slash | Basic profile | Website |
| CSK Ops, not on dev | `/api/auth/callback` | Basic profile | Website |

Bookie also needs the API resource *Refresh the choir website*.

To check or renew an app's client, name the app, such as `scripts/setup/wizard-hub-clients.sh --staging csk-ops`.
The script asks before it replaces a client. The old secret works until you disable the old client
in Hub.

## Infrastructure sign-in with GitHub

Grafana, Mailpit and the optional database page sign-in are independent of CSK Hub. Only members of the
`chalmers-choir/webmasters-active` team may sign in. Manage its membership in GitHub; mere
organization membership is not enough.

Create an **OAuth App**, owned by the organization, in [Developer settings](https://github.com/organizations/chalmers-choir/settings/applications):

| Application | Homepage | Authorization callback URL |
| --- | --- | --- |
| CSK Grafana | `https://grafana.chalmerssangkor.se` | `https://grafana.chalmerssangkor.se/login/github` |

Generate a client secret. Grafana requests only `user:email` and `read:org` to identify
the user and verify membership; approve its access to the organization if its OAuth App
restrictions require it. The approved team is `webmasters-active` (GitHub team ID
`21242525`), fixed in the Compose file, not a secret or per-deployment setting.

Put the client ID and client secret in the production observability stack file in `.secrets/`
(see [stack.env.example](../infrastructure/observability/stack.env.example)).
See [Grafana's GitHub provider](https://grafana.com/docs/grafana/latest/setup-grafana/configure-access/configure-authentication/github/).

To renew credentials, create a new secret for the OAuth App, update the observability stack's
encrypted settings and Portainer using [Change a value](environment.md#change-a-value), test sign-in,
then revoke the old secret. For ordinary operator access changes, change team membership.

Mailpit uses its [own GitHub OAuth App](mailpit.md#set-it-up), not Grafana's client secret.

The on-demand [database page](database-browser.md#set-it-up) uses its own GitHub OAuth App per
stack (production or combined staging/DEV) and the same required team. Test staging before setting up production.

## From outside

An app runs without these, with that feature turned off.

| Credential | Stack | Without it | From |
| --- | --- | --- | --- |
| `SMTP_*`, with `EMAIL_MODE=smtp` | `csk-hub` | Invitations and notifications are only logged | the choir's email account |
| `SMTP_*`, with `EMAIL_MODE=smtp` | `csk-bookie` | Ticket emails wait in a queue | the choir's email account |
| `SMTP_*` | `observability` | [Alerts](observability.md#alerts) show only in Grafana | the same account as `csk-hub` |
| `MOLLIE_LIVE_API_KEY`, `MOLLIE_TEST_API_KEY` | `csk-bookie` | Tickets can't be bought | the choir's Mollie account, under **Developers → API keys** |
| `NEXT_PUBLIC_POSTHOG_KEY` | `chalmers-sangkor` | Visits aren't counted | the choir's PostHog project, under **Settings → Project** |
| `POSTHOG_API_KEY`, with `POSTHOG_PROJECT_ID` | `chalmers-sangkor` | The website's admin has no statistics page | the choir's PostHog, under **Settings → Organization → Service accounts**, so it doesn't belong to a person. Give it only *Query: Read* |

Staging and dev must never have the live Mollie key, and must not send email to
members. [Mailpit](mailpit.md) is for that.

`TRUSTED_PROXIES` isn't secret, but comes from the server: the subnet of the network `traefik_proxy`,
shown in Portainer under **Networks**. It is the same in every environment.

## GitHub

### CSK Ops GitHub operator login

Hub sign-in remains available for authorized choir administrators to view status. To enable
operator access, register a separate OAuth App for each environment under the
[chalmers-choir organization OAuth App settings](https://github.com/organizations/chalmers-choir/settings/applications).
Set the homepage and authorization callback as follows:

| Environment | Homepage | Authorization callback |
| --- | --- | --- |
| Staging | `https://staging-ops.chalmerssangkor.se` | `https://staging-ops.chalmerssangkor.se/api/auth/github/callback` |
| Production | `https://ops.chalmerssangkor.se` | `https://ops.chalmerssangkor.se/api/auth/github/callback` |

Only active members of the existing `chalmers-choir/webmasters-active` team may sign in as operators.
If the organization restricts OAuth App access, approve the OAuth Apps so Ops can check the
signed-in user's active team membership.
Ops requests the `read:org` scope; no repository write permissions are needed for login.

In each environment's existing `csk-ops` settings file, add the OAuth App's client ID as
`GITHUB_CLIENT_ID` and generated client secret as `GITHUB_CLIENT_SECRET`. The operator team is fixed by the
application, not configured in Portainer.
Use the [normal encrypted settings procedure](environment.md#change-a-value): save both new
credentials together, review their names, encrypt and commit, then plan and apply to the matching
Portainer stack before deploying the Ops release. Keep the existing Hub credentials and
`COOKIE_SECRET` unchanged. Old image versions ignore the new settings, and leaving both GitHub
credentials unset keeps Hub-only access.

After the Ops release, verify a Hub administrator can still view status, a GitHub operator can
sign in, and a GitHub account outside `chalmers-choir/webmasters-active` is denied.

### CSK Ops read diagnostics

The optional Klokkylen pilot adds operator-only, read-only diagnostics without replacing Hub login,
GitHub operator login, public health or Loki/Grafana. Leave both new settings empty until ready.

1. First deploy and verify Hub's API resource registry in the target environment; it must support
   service-only clients and per-resource scopes. In that Hub's **Admin → Clients**, register an API
   resource for the exact target Klokkylen origin (`https://dev-klokkylen.chalmerssangkor.se`,
   `https://staging-klokkylen.chalmerssangkor.se` or `https://klokkylen.chalmerssangkor.se`). Give it
   only `api:klokkylen.diagnostics.read`. Register a separate service-only Ops client in that Hub,
   with only that resource/scope grant; do not give it sign-in, delegated or write permissions.
2. Use the [encrypted settings procedure](environment.md#change-a-value). In the target Klokkylen
   file, set `DIAGNOSTICS_CLIENT_ID` to the new public machine client ID. In the matching Ops stack,
   set the single-line JSON `DIAGNOSTICS_CLIENTS` to a map keyed by target tier (`development`,
   `staging`, `production`), with `clientId` and `clientSecret` in each entry. For example, the
   shape for staging is `{"staging":{"clientId":"<id>","clientSecret":"<secret>"}}`. Keep the whole
   value secret; do not reuse login credentials or another target's credentials. Use staging Ops
   for staging and, optionally, DEV; production Ops initially for production only. Staging Ops
   must never contain a production entry. The Klokkylen receiver accepts one client ID per target.
3. Encrypt, review and merge the settings-only changes. Pull main, then plan each matching stack
   separately with `scripts/csk portainer plan <environment> <stack>` and apply only that plan's
   reviewed digest. Use `dev` / `klokkylen-dev`, `staging` / `klokkylen-staging` or `production` /
   `klokkylen` for receivers, and `staging` / `csk-ops-staging` or `production` / `csk-ops` for Ops.
   Where the receiver is deployed in shared DEV, the next normal DEV deployment copies the current
   base Compose contract. Old versions ignore the new variables; deploy a receiver before enabling
   its target in Ops. Test staging before configuring production.
4. Verify a GitHub operator sees direct Klokkylen feature-health and storage counts; inventory runs
   only when explicitly requested. Confirm a Hub viewer has no technical diagnostics, omitted
   target credentials show unconfigured, and public health and Grafana are unchanged.

To roll back, revoke the affected service client's read grant in its own Hub, clear the corresponding
Klokkylen `DIAGNOSTICS_CLIENT_ID` and remove that entry from the encrypted Ops JSON, then apply the
reviewed stack plans. Empty values do not clear Portainer automatically: also remove the variable
there if clearing it entirely, as described in [Change a setting](environment.md#change-a-value).
Keep the existing login clients and cookie secrets unchanged. A DEV reset can rebuild demo-client
registrations; recheck its machine grant before expecting diagnostics to resume.

### `CSK_INFRA_TOKEN`

Lets an app's release start a deployment here. It is an Actions secret in each app's repository, and it
expires. It can't change code or merge anything.

Create or renew it for all apps with

```bash
scripts/setup/wizard-infra-token.sh
```

You need GitHub CLI and permission to change Actions secrets in the apps. The script opens GitHub's form
and saves the token in each repository. To do it by hand, create a **fine-grained token** with

- resource owner `chalmers-choir`, and only the repository `csk-infra`
- the permission *Actions: Read and write*, and nothing else

and save it with `gh secret set CSK_INFRA_TOKEN -R chalmers-choir/<app>`. An owner may have to approve it
under the organization's **Settings → Personal access tokens → Pending requests**.

Keep the old token until a release has worked with the new one. When it is missing or has expired, the
app's *Release* run fails at `Dispatch verified release pins`. Renew the token and rerun the failed job.

### Release bot

The bot that opens and merges deployments is a GitHub App, installed only on this repository.

| Setting here | Value |
| --- | --- |
| Actions variable `CSK_RELEASE_APP_CLIENT_ID` | The app's client ID |
| Actions secret `CSK_RELEASE_APP_PRIVATE_KEY` | Its private key, the whole PEM file |

**To renew the key**, generate a second one in the
[app's settings](https://github.com/organizations/chalmers-choir/settings/apps), save it in the secret,
and run *Propose deployment* on `main` with **check_only**. Delete the old key when that passes.

**To create the app again**, add a private GitHub App in the organization with webhooks off. Give it read and
write access to *Contents* and *Pull requests*, and read access to *Checks*. Install it only on
csk-infra, and fill in the two settings above.

### Dev webhooks

One secret per app in this repository's environment `dev`, which tells Portainer to deploy. See
[Dev](dev.md#webhooks).

## Coding agents

A Grafana token lets agents search the logs, production included, and nothing else. It expires. It is saved
in their Claude cloud environment, not here. See
[how to create, renew and revoke it](observability.md#let-coding-agents-read-the-logs).

The password of dev's [demo accounts](dev.md#accounts) lets them sign in there. It is saved here as
`DEMO_PASSWORD`, and in their cloud environment. See
[how to give an agent access, and change it](https://github.com/chalmers-choir/.github/blob/main/docs/agents-on-dev.md#give-an-agent-access).

## Your own

| Credential | Where | Renew it |
| --- | --- | --- |
| age key | `~/.config/sops/age/keys.txt` | [Add the new key and remove the old one](secrets-cli.md#add-or-remove-a-maintainer) |
| Portainer access token | `.env` | In Portainer, under your account → **Access tokens** |
