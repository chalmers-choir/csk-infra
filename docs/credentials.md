# Credentials

Every password, key and token: what it is for, where it comes from and how to renew it. The steps for
changing one that belongs to a stack are in [Change a setting or secret](environment.md).

Note owners and expiry dates somewhere private, not here.

## Independent backups

SOPS is the source of truth for stack settings. Keep the following independent recovery copies:

| What | Why |
| --- | --- |
| [SOPS recovery private key](secrets-cli.md#the-recovery-key) | Two separately stored, encrypted copies; needed to recover committed settings |
| `MESSAGE_ENCRYPTION_KEYS` | Essential to decrypt Hub messages, including from retained database backups |
| `BETTER_AUTH_SECRET` | Protects existing authentication data, not just sign-in cookies |
| `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` | Preserve existing push subscriptions |
| Grafana [local administrator login](observability.md#who-can-read-and-write) | Independent log access when GitHub sign-in or Hub is unavailable |

Keep the production application keys and emergency login in the choir's password manager, accessible
only to trusted maintainers. Keep them separate from database backups. Apply the same rule to staging
and dev if their data must be recoverable; never reuse keys between environments. Other stack credentials
can normally be restored from SOPS or reissued.

The maintainer who rotates a credential must update its independent backup at the same time. Record
backup ownership and recovery details privately. Periodically have another authorized maintainer
retrieve the copies independently and, as part of an isolated recovery drill, verify that they can
restore the matching Hub data, open older messages, sign in with 2FA and issue OIDC tokens. Verify
Grafana's local login and Loki queries from a fresh browser session without GitHub sign-in. The
[disaster recovery plan](https://github.com/chalmers-choir/csk-infra/issues/70) tracks those drills.
Never publish keys, recovery locations or real member data.

## Generated secrets

`scripts/secrets/generate-secrets.py` creates these, and they never expire.
[Rotate them](environment.md#rotate-a-generated-secret) if someone who shouldn't have them might.

| Secret | Stack | When you rotate it |
| --- | --- | --- |
| `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD` | each app, and `postgres` | The app can't reach its database until both stacks are updated |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | each app, and `storage` | Empty both. [Delete the old key](storage.md#replace-a-key) afterwards |
| `POSTGRES_ADMIN_PASSWORD` | `postgres` | [Change it in PostgreSQL first](postgres.md#change-the-administrators-password) |
| `GARAGE_RPC_SECRET`, `GARAGE_ADMIN_TOKEN` | `storage` | File storage restarts |
| `BETTER_AUTH_SECRET` | `csk-hub` | **Do not replace directly.** [Plan a safe rotation](#hubs-authentication-secret) |
| `MESSAGE_ENCRYPTION_KEYS` | `csk-hub` | **Never empty it.** [Put a new key before the old one](#hubs-message-key) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | `csk-hub` | Empty both. Everyone must turn on push notifications again |
| `COOKIE_SECRET` | `csk-bookie`, `klokkylen`, `utantill`, `chalmers-sangkor`, `csk-ops` | Existing authentication cookies become invalid |
| `MAILPIT_COOKIE_SECRET` | `mailpit` | Everyone signs in with GitHub again |
| `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_SECRET_KEY` | `observability` | [Follow the log guide](observability.md#who-can-read-and-write) instead |

### Hub's message key

`MESSAGE_ENCRYPTION_KEYS` encrypts the Messages between members. **If it is lost, they can never be read
again**, not even from a database backup. Its encrypted copy in `secrets/` can be opened only with a
maintainer's age key, so also keep production's value in a password manager. Don't keep it together with
database backups.

To rotate it, [change the value](environment.md#change-a-value) to a new key from `openssl rand -hex 32`, a
comma, and then the old value. New Messages use the first key, and the old key still opens the older ones.
Update the copy in the password manager too. Retain every historical key needed by current messages
or retained database backups. Hub does not re-encrypt old messages on rotation. The Messages
diagnostic detects missing keys; restore the original keys rather than generating replacements.
See [Hub's message encryption guide](https://github.com/chalmers-choir/csk-hub/blob/master/docs/operations/configuration.md#message-encryption).

### Hub's authentication secret

`BETTER_AUTH_SECRET` signs authentication cookies and protects encrypted authentication data,
including TOTP secrets, recovery codes and JWT signing private keys. Losing it can prevent 2FA
sign-ins and token issuance; generating a replacement does not recover that data. Keep the original
with the independent backups. If it is lost, recover the matching value before attempting repairs.

Hub currently uses the singular setting, and infrastructure passes only that setting into its API
container. Better Auth supports versioned key rotation with `BETTER_AUTH_SECRETS`; see its
[secret rotation guide](https://better-auth.com/docs/reference/security#secret-rotation).
**Do not simply replace the singular secret.** Before a planned rotation:

1. Check the exact deployed Better Auth version and verify its versioned-secret support. Prepare a
   reviewed configuration change that passes the versioned setting while retaining the original
   singular secret for legacy encrypted data. Hub also uses the singular secret for message read
   tokens; account for that in the test.
2. In an isolated environment with disposable accounts, create 2FA, recovery codes, sessions and
   signing keys using the old configuration. Test the new configuration with a new versioned key
   first and the original secret retained. Verify existing 2FA and recovery codes, OIDC login and
   token issuance, fresh sign-ins, message read tokens and rollback. Do not proceed if any fails.
3. Back up all needed keys and the matching database, then apply the reviewed settings using the
   [normal procedure](environment.md#change-a-value). Expect pending authentication flows or old
   sessions to need restarting. Verify the same journeys after deployment.
4. Keep the original secret and previous key versions for as long as live encrypted data or retained
   backups need them. A suspected compromise requires a separate incident recovery plan; retaining
   a compromised key for decryption is not the same as revoking it.

No rotation is needed solely to establish the backup. Test the procedure against the version
actually deployed before using it on production; do not make ad hoc changes to Better Auth tables.

## Application cookie keys

The generator creates a distinct application cookie key per app and environment. Keep it separate
from the OIDC client secret. Before deploying an application that
adopts the shared sign-in package, generate the new settings, encrypt/commit them and use the
[Portainer plan/apply procedure](environment.md#change-a-value). Review the plan: only the intended
app's cookie key should be newly set. Existing Klokkylen and Ops keys are retained. Do not rotate the
Hub client secret or copy a cookie key between environments. The app's existing version can run with
the additional variable before the adoption release.

## Hub sign-in clients

The other apps and CSK Ops sign in through Hub, each with its own client. All stacks use
`OIDC_CLIENT_ID` and `OIDC_CLIENT_SECRET`; the app chooses the matching Hub from `ENVIRONMENT`.
Create them with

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

Bookie uses a [separate machine client](#bookie-website-refresh) to refresh website Concerts;
its organizer login client should have no machine grant.

To check or renew an app's client, name the app, such as `scripts/setup/wizard-hub-clients.sh --staging csk-ops`.
The script asks before it replaces a client. The old secret works until you disable the old client
in Hub.

## Bookie website refresh

Bookie signs organizers in through its existing Login Client. Its server separately obtains machine
tokens to refresh website Concerts. Use a dedicated Service Client per environment, with only
`api:website.revalidate` on the exact website origin. Bookie derives the website origin from `ENVIRONMENT`. Set
`API_CLIENT_ID` and `API_CLIENT_SECRET` separately from the login pair. Do not copy login
credentials or another environment's service credentials.
The existing website accepts service tokens by issuer, audience and scope, so changing Bookie's client
ID does not require a website deployment.

1. In the target Hub's **Admin → Clients**, find or register a Website API resource using the exact
   [website origin](architecture.md#environments) for that environment and scope `api:website.revalidate`.
   Preserve any other scopes, including diagnostics. Do not duplicate the resource.
2. Restore Bookie's settings and run `scripts/setup/wizard-bookie-service-client.sh --staging`
   (or `--production` / `--dev`). The staging and production wizard guides you through creating a
   Service Client with only that scope. For DEV, restore Hub's settings too; the wizard prepares
   matching credentials for its demo seed.
3. Review and encrypt the settings, then apply them using [Change a setting](environment.md#change-a-value).
   For DEV, merge both encrypted files together and [reset Hub](dev.md#demo-data) with the new seed.
4. Verify Bookie organizer login and a successful website refresh (HTTP 204 and updated Concerts).

If upgrading from a combined Bookie client, remove its machine grants using the existing Hub Admin
UI **before** deploying the split-client Hub release. Keep the login credential, redirects and user
permissions. Website refresh can be unavailable until the separate client is configured and deployed.
Already-issued machine tokens can remain valid until expiry. No intermediate Hub release is needed.

## Portfolio service clients

Hub, Klokkylen, Utantill and the website can each have an independent outbound Service Client.
They do not need a client to verify incoming tokens. Their existing API resources already identify
their receiver origins; check the exact origins using [the Ops resource checklist](#csk-ops-read-diagnostics)
without duplicating or changing existing resources. Bookie and Ops keep their existing clients and grants.
Prepare these optional credentials now to grant an app a specific API scope later without changing
its Portainer secret again. Do not grant access merely to provision a client.

First release and deploy the Hub version that permits a Service Client with no grants and seeds
these clients in DEV. Then, in an updated Infra checkout, restore the settings for each tier.
For staging, for example:

```bash
scripts/csk secrets decrypt staging
scripts/setup/wizard-service-clients.sh --staging
```

Follow the wizard in that environment's Hub Admin → Clients. It skips existing credentials, saves
only the returned ID and secret from each new Service Client, and does not rotate or grant access.
Run the same two commands for production (`production`, `--production`). Never copy a client
between environments or reuse a Login Client. Review and encrypt the changed files as the wizard
shows. Merge only encrypted settings and [plan/apply](environment.md#change-a-value) each changed
stack separately; the plan should show only the intended service pair.

For DEV, no browser registration is needed:

```bash
scripts/csk secrets decrypt dev
scripts/setup/wizard-service-clients.sh --dev
scripts/secrets/generate-secrets.py --dev
```

The wizard generates or preserves the same four pairs on reruns, and the generator derives Hub's
`DEMO_SERVICE_CLIENTS` from their restored settings. The new setting belongs only to DEV Hub's seed,
not to its API or production/staging. Review and encrypt all four related settings together and
merge them. Deploy the updated Hub seed to DEV, then apply the four stack plans and
[reset DEV Hub](dev.md#demo-data) once. Verify that all four Service Clients are present with no
grants after reset, and Bookie refresh and Ops diagnostics continue to use their own clients.
In staging and production, later grant only the exact scope required by the application.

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

GitHub operators can read feature health and supported storage diagnostics directly from applications.
This is separate from human sign-in, public health and Loki/Grafana. Ops uses one dedicated service
client per target Hub, with a separate read scope for each application's API. No receiver-side client
ID or additional credential is needed.

1. Deploy and verify the target Hub's API resource registry and the diagnostics receivers you want to
   enable. Restore the Ops settings with `scripts/csk secrets decrypt staging` or `production`, then
   choose one target:

   ```bash
   scripts/setup/wizard-ops-service-client.sh --staging
   scripts/setup/wizard-ops-service-client.sh --production
   ```

   Start with staging. For DEV, follow the separate [seed setup](dev.md#ops-service-client); do not register a new
   client by hand. The staging/production wizard lists
   each application's exact [public origin](architecture.md#environments) and diagnostics scope.
   In the target Hub's **Admin → Clients**, register the resources for the deployed receivers or add
   the scope to an existing resource without removing its other scopes. For the Website API, locate the existing
   resource with the exact website origin first (Bookie already uses `api:website.revalidate` on it). Edit it to add
   `api:chalmers-sangkor.diagnostics.read` alongside the previous scope; do not create a duplicate resource or remove
   the Bookie grant. Grant the corresponding
   machine scopes to the same service-only Ops client. Do not grant user sign-in, redirects,
   delegated or write permissions. Enable the [optional maintenance scopes](#enable-storage-cleanup-in-ops) separately.
2. If the target already has a service client, edit its existing grants in Hub. There is no need to
   rotate the credentials, change encrypted settings or restart Ops to add a scope; existing tokens
   may need to expire. The wizard defaults to retaining credentials. Choose replacement only if
   the client was lost, reset or revoked, or its secret needs rotating.
3. For a new or replacement client, the wizard saves only that target's entry in
   `DIAGNOSTICS_CLIENTS` in the restored Ops settings. Keep the whole JSON map secret and never reuse
   login credentials or another target's credentials. Staging Ops must never contain a production
   entry. Review, encrypt and merge the settings change. Pull main, then plan the matching stack
   with `scripts/csk portainer plan staging csk-ops-staging` or
   `scripts/csk portainer plan production csk-ops`. Review the plan before applying its digest,
   using the [normal settings procedure](environment.md#change-a-value).
4. Sign in to staging Ops with GitHub. Verify direct feature health is current for each enabled
   receiver and that supported storage diagnostics show counts; bucket inventory runs only when
   explicitly requested. Check that absent grants or unavailable receivers fall back visibly to
   legacy feature health without claiming a direct success. Verify Hub viewers cannot see private
   diagnostics and that public health, Grafana and existing independent alerts still work. Test
   staging before enabling production.

Use one feature-health view in Ops with its source clearly identified. Keep the existing feature-check
logs and alerts until their direct replacements have equivalent coverage, including the domain-wait
classifications for Bookie and the website. Only then remove redundant feature-health schedulers;
keep unrelated jobs and independent availability alerts.

To disable diagnostics for one app, revoke just that application's read scope from the Ops service
client in the target Hub; other grants and credentials stay. To retire diagnostics for a whole target, revoke the
affected service client, remove its entry from the encrypted Ops JSON and apply the reviewed Ops
stack plan. Previously issued short-lived tokens may remain valid until expiry. Empty values do not
clear Portainer automatically: also remove the variable there if clearing it entirely, as described
in [Change a setting](environment.md#change-a-value). Keep existing login clients and cookie secrets
unchanged. In DEV, the seed recreates the same service-only client and resources after resets when
`DEMO_OPS_SERVICE_CLIENT` is set. See [DEV setup](dev.md#ops-service-client).

### Enable storage cleanup in Ops

Maintenance is optional; the diagnostics setup above grants no write access. Once the storage cleanup
receivers and Ops are deployed, a maintainer can enable each app separately without changing the existing
Ops service-client credentials, encrypted settings or Portainer stacks.

1. Start in [staging Hub](https://staging-portal.chalmerssangkor.se/admin/oidc-clients). In **Admin → Clients**,
   find each existing API resource by its exact [staging public origin](architecture.md#environments).
   Add only the matching scope below, keeping its diagnostics scope and any other existing scopes.
2. Grant those same scopes to the existing **staging Ops service-only client**, only for apps whose cleanup
   you want to enable. Keep its diagnostics grants. Do not grant wildcard, login, delegated or other write
   permissions. No new resource, client or secret is needed.

   | Existing API resource | Optional command scope |
   | --- | --- |
   | Hub API | `api:csk-hub.maintenance.storage-cleanup.run` |
   | Bookie API | `api:csk-bookie.maintenance.storage-cleanup.run` |
   | Klokkylen API | `api:klokkylen.maintenance.storage-cleanup.run` |
   | Utantill API | `api:utantill.maintenance.storage-cleanup.run` |
   | Website API | `api:chalmers-sangkor.maintenance.storage-cleanup.run` |

3. Allow previously issued tokens to expire. In staging Ops, sign in as a GitHub operator and check the
   command catalog. Discovery does not prove execution permission: Ops requests the exact command token
   at confirmation. On an ungranted staging app, verify that Ops reports the command was not sent due to
   missing service permission. A Hub-only viewer must not be able to run commands. Choose a disposable
   granted staging target and explicitly confirm cleanup; check its deleted/failed counts and audit result.
   Never automatically retry an uncertain result.
4. Only after staging is validated and a maintainer approves production, repeat steps 1–2 in
   [production Hub](https://portal.chalmerssangkor.se/admin/oidc-clients) for the **production Ops service-only
   client** and exact production resources. Verify the catalog and grants before running any commands.
   Staging Ops must not receive production credentials or production command grants. DEV grants are
   maintained by the separate [seed setup](dev.md#ops-service-client).

To disable cleanup, remove only the affected command scope from that environment's Ops client, preserving
diagnostics and other grants. Previously issued tokens remain valid until expiration.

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
