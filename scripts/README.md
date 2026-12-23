# scripts

| Script | What it does |
| --- | --- |
| [csk](../docs/secrets-cli.md) | Encrypts, recovers and compares SOPS files. Plans and applies Portainer updates. |
| [generate-secrets.sh](#generate-secretssh) | Writes every stack's variables to `.secrets/`, generating the random ones. |
| [wizard-ghcr.sh](#wizard-ghcrsh) | Checks anonymous access to every pinned app image and guides package publication. |
| [wizard-infra-token.sh](#wizard-infra-tokensh) | Sets or renews the deployment secret across the five app repositories. |
| [wizard-hub-clients.sh](#wizard-hub-clientssh) | Walks you through creating each app's Hub sign-in client and writes its issuer, ID and secret to `.secrets/`. |
| [wizard-portainer-stack.sh](#wizard-portainer-stacksh) | Creates any declared production or staging stack through Portainer, decrypting its committed secrets and applying its environment. |
| [check-env.sh](#check-envsh) | Checks that each stack's `compose.yml` and `stack.env.example` name the same variables. CI runs it. |
| [deploy-release.sh](deploy-release.sh) | Deploys a release to staging and opens its production PR: everything the deploy workflow does, runnable by hand ([emergency.md](../docs/emergency.md)). |
| [check-stacks.sh](check-stacks.sh) | Checks every Compose file on its own and merged, as Portainer reads them, and that every `migrate` runs `bun run db:migrate`. CI runs it. |
| [check-deployment.sh](check-deployment.sh) | Waits for a stack to serve the release its pins file names, and loads its front page. The *Check deployment* workflow runs it after each deployment. |
| [pin-release.sh](pin-release.sh) | Checks a release's image references and pins them in a pins file. The deploy workflow runs it. |
| [version-newer.sh](version-newer.sh) | Compares two versions by semver, so the deploy workflow never moves staging back. |

For [shared dev](../docs/dev.md), use `wizard-portainer-stack.sh --dev-secrets` to generate and commit encrypted values, then `wizard-portainer-stack.sh --dev [app ...]` to provision all or selected apps and install their GitOps webhooks. Use `wizard-hub-clients.sh --dev` for sign-in and `wizard-infra-token.sh --dev <app>` only for missing release dispatch tokens.

## generate-secrets.sh

Writes the environment variables for every stack to `.secrets/<stack>.env` in your checkout,
ready for [SOPS encryption](../docs/secrets-cli.md). Recover existing files before generating.
Before writing, it checks every key in committed SOPS files against the local `.secrets` files.
Missing or different committed values stop the run; new local keys are allowed. This check needs
Python 3, SOPS, and an authorized age identity when encrypted files exist. Run it from anywhere:

```bash
scripts/generate-secrets.sh
```

It needs bash (macOS's built-in 3.2 is enough) and openssl. `.secrets/` is gitignored, and every
file it writes is readable only by you. Encrypt, review, commit and push before Portainer plan/apply.

### What it writes

One file per stack, with assignments in the order of its `stack.env.example`. Comments and
blank lines stay in the example, not in the generated or encrypted files:

| File | From |
| --- | --- |
| `csk-hub.env`, `csk-bookie.env`, `klokkylen.env`, `utantill.env`, `chalmers-sangkor.env` | `base/<app>/stack.env.example` |
| `postgres.env` | `infrastructure/postgres/stack.env.example` |
| `storage.env` | `infrastructure/storage/stack.env.example` |
| `observability.env` (production only) | `infrastructure/observability/stack.env.example` |

For each variable, in order of preference:

1. **The value already in your `.secrets` file**, if there is one. It never replaces a value, so
   running it again is safe and never changes a password in use.
2. **The example's default**, such as `PUBLIC_HOST=portal.chalmerssangkor.se`.
3. **A generated value**, if the variable is a random secret it knows:

   | Variables | Generated as |
   | --- | --- |
   | `POSTGRES_PASSWORD`, `POSTGRES_APP_PASSWORD`, `POSTGRES_ADMIN_PASSWORD`, `BETTER_AUTH_SECRET`, `GARAGE_RPC_SECRET`, `S3_SECRET_ACCESS_KEY`, `GRAFANA_ADMIN_PASSWORD`, `GRAFANA_SECRET_KEY` | 64 hex digits (`openssl rand -hex 32`) |
   | `GARAGE_ADMIN_TOKEN`, `KLOKKYLEN_COOKIE_SECRET`, `KLOKKYLEN_HUB_TOKEN_KEY` | 32 random bytes, base64 |
   | `S3_ACCESS_KEY_ID` | `GK` and 24 hex digits, Garage's key format |
   | `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | a P-256 key pair for web push, base64url |

4. **Empty**, for everything that comes from somewhere else: Hub sign-in clients, Mollie, SMTP,
   `TRUSTED_PROXIES` and the like. It lists these at the end, per stack.

Two variables are **always rebuilt from the app files**, so both sides of a shared secret match:

- **`DATABASES`** in `postgres.env`: one `<database>,<owner password>,<app password>` entry per app,
  from each app's `POSTGRES_PASSWORD` and `POSTGRES_APP_PASSWORD`.
- **`STORAGE_BUCKETS`** in `storage.env` uses each app's own key and HTTPS origin,
  `https://<PUBLIC_HOST>`. All apps use the environment's public S3 endpoint.

### Staging

```bash
scripts/generate-secrets.sh --staging
```

writes the same files for the staging stacks as `.secrets/<stack>-staging.env`, named like the
Portainer stacks (`csk-hub-staging.env`, `postgres-staging.env`, …), following the same rules
with three differences:

- **Every secret is its own.** Staging never reuses a production password or key; its
  `DATABASES` and `STORAGE_BUCKETS` are rebuilt from the staging app files.
- **Staging's hosts and names** replace the examples' production defaults: each `PUBLIC_HOST`,
  `S3_HOST`, `S3_ENDPOINT`, staging Hub as every app's Hub issuer (`HUB_ISSUER`,
  `BOOKIE_HUB_ISSUER`, `KLOKKYLEN_HUB_ISSUER`, `UTANTILL_HUB_ISSUER`), the website's and Bookie's
  links to each other, `DATABASE_NETWORK`, `POSTGRES_VOLUME` and `TRAEFIK_ROUTER`
  ([staging.md](../docs/staging.md)).
- **`TRUSTED_PROXIES` is copied from production's files**, the same Traefik network, so run it
  without `--staging` first.

The values that come from elsewhere stay empty as for production. Register the Hub sign-in
clients in staging Hub, and give Bookie only `MOLLIE_TEST_API_KEY`.

### Hub's VAPID pair

Hub's API serves the public key to browsers, so the pair is an ordinary stack secret: changing it
needs no release. A new pair stops every existing push subscription, though, so the script:

- generates it only when **both** halves are missing, never replaces it;
- stops if only one half is there: restore the other half, or remove both.

Staging used to copy production's pair, when Hub's web image had the key built in (before Hub
0.3.0). A staging file made then still holds production's pair, and keeps it. To give staging its
own, empty both halves in `.secrets/csk-hub-staging.env`, rerun with `--staging` and update the
stack; browsers subscribed on staging subscribe again.

### What it prints

For each stack: `unchanged`, or `written` followed by what it generated, what it rebuilt, what it
dropped, and what's still empty. When a file changes, the previous one is kept next to it as
`<stack>.env.<timestamp>.bak`. Delete those after verifying recovery from the encrypted commit.

Variables that are no longer in a stack's example are **dropped** from its file, so the files
follow the stacks as they change.

### When to run it

- **Setting up**, before creating any stack ([docs/setup.md](../docs/setup.md#2-credentials)).
- **After a stack gains or loses a variable**: pull, run it, fill in what's new, and update the
  Portainer stack ([docs/environment.md](../docs/environment.md#adding-changing-or-removing-a-variable)).

### Changing it

- **A new stack:** add a line to the `stacks` list at the top (name, folder, database or `-`).
  If it has a database, it gets a `DATABASES` entry automatically. A stack that serves every
  environment, like `observability`, also goes in `PRODUCTION_ONLY` in `scripts/csk`.
- **A new random secret:** add its name to the `fill` function, with how to generate it.
- Each app in `stacks` with a database also gets a bucket. Include the S3 variables in its template.

Test a change from an empty `.secrets/` (move yours aside first), run it twice to check the second
run reports every stack unchanged, and run `shellcheck scripts/generate-secrets.sh`.

## wizard-ghcr.sh

Run `scripts/wizard-ghcr.sh` with Bash, curl and jq before the first deploy of a new image.
It reads all three environments' local Compose pins, deduplicates references and requests each manifest
by digest using an anonymous GHCR pull token. This checks registry access without downloading layers.

On access denial, review the package in GitHub. **Making a package public is permanent** and
exposes its other versions too. Only publish approved packages. The wizard retries after your
manual change and exits nonzero with any unresolved pins. For a missing digest or network error,
check the release and connectivity before changing visibility.

## wizard-infra-token.sh

Run `scripts/wizard-infra-token.sh` from a terminal with GitHub CLI signed in to github.com
and permission to manage Actions secrets on all five app repositories.
It opens the fine-grained token form or accepts an existing token. Check the scope and approval
in [credentials.md](../docs/credentials.md#csk_infra_token) before continuing.

The wizard reads the token once with echo off and sends it through stdin to GitHub CLI for
each repository after confirmation. It never saves the token locally. Repository secrets override
an organisation secret of the same name. If you manage this centrally, renew the organisation
secret instead. Writes are independent. On partial failure, run the printed retry commands
with the same token. Keep the previous token active until you verify the release workflows.

## wizard-hub-clients.sh

Utantill, Klokkylen, Bookie, the website and Grafana sign in with Hub, each through its own client in Hub's
**Admin → OIDC clients**. This wizard takes you through creating them one app at a time: it opens
Hub, shows exactly what to enter in the *Create client* form (name, callback, scopes and access
control), puts the callback on your clipboard, and asks for the client ID and secret Hub shows. It
writes them, with the issuer, to the app's `.secrets` file.

```bash
scripts/wizard-hub-clients.sh            # production Hub, .secrets/<app>.env
scripts/wizard-hub-clients.sh --staging  # staging Hub, .secrets/<app>-staging.env
```

Recover existing files or generate new ones first. The wizard reads each app's `PUBLIC_HOST` and Hub's host from those
files. It needs a terminal, a Hub Admin account, and a Hub release with Utantill access control
(liamcco/csk-hub#31).

- **Running it again is safe.** An app that already has a client in its file is skipped unless you
  ask to replace it. For existing clients, the wizard opens the Hub OIDC clients page and shows
  the ID, callback, and permissions to inspect there. Leave an app's ID and secret empty to skip
  it; it keeps running with sign-in off.
- **It writes only the client's variables.** Written values move to the end of the file; the next `generate-secrets.sh` run puts
  them back in the example's order.
- **After saving**, run `scripts/csk secrets encrypt production` (or `staging`), review,
  commit and push. Use [Portainer plan/apply](../docs/secrets-cli.md) for each changed stack.

What each client needs, which the wizard shows:

| App | Callback | Can read | Access control | API resources |
| --- | --- | --- | --- | --- |
| Utantill | `/api/auth/callback` | nothing | Utantill access control | none |
| Klokkylen | `/api/auth/callback` | Basic profile | Klokkylen access control | none |
| Bookie | `/api/staff/hub/callback` | Basic profile | Bookie access control | Refresh the choir website |
| Chalmers Sångkör | `/api/admin/oidc/callback/` (with the slash) | Basic profile | Website access control | none |
| Grafana (production only) | `/login/generic_oauth` | Basic profile | Website access control | none |

**Changing it:** an app's client is one `client` line near the end, with its form values. The
library above the `STAGES` marker comes from the `/wizard` skill and stays as it is.

## wizard-portainer-stack.sh

Creates a stack declared under `infrastructure/` or `base/` in either environment. It checks
Portainer for an existing stack of that name, decrypts the selected committed SOPS file in memory,
lets you choose a Docker endpoint, then creates the Git backed stack and verifies its paths and
environment values through the API. It reads `SOPS_AGE_KEY_FILE` from the shell or
`.env`, and detects the SOPS guide's `~/.config/sops/age/keys.txt` and macOS's
`~/Library/Application Support/sops/age/keys.txt`. It requires Python 3, `scripts/csk`
prerequisites, a Portainer API key in the repo's `.env`, and a terminal.

For staging app stacks, an empty or missing `TRUSTED_PROXIES` is read from the selected endpoint's
`traefik_proxy` Docker network, as required by [staging setup](../docs/staging.md).

```bash
scripts/wizard-portainer-stack.sh
```

The wizard reads the Compose files, allowed environment keys, and encrypted values from the
same GitHub `main` revision. It checks the SOPS recipients against that revision's policy and
sends only declared keys. Review and merge Compose and encrypted secret changes before running
it. Portainer follows `main` with five-minute Git polling. The wizard rechecks the branch before
creating the stack and checks Portainer's cloned commit afterward. If `main` moves during the
create request, the stack may already exist when the wizard reports the mismatch. Inspect it in
Portainer before retrying. If an app needs Hub sign-in, create its client first
with [wizard-hub-clients.sh](#wizard-hub-clientssh), encrypt and merge the changed stack secrets,
then run this wizard. It creates the services, so confirm only when the selected environment and
stack are ready to deploy.

After creation the wizard shows the DNS record for apps, storage and Grafana. PostgreSQL stays private.
For apps it checks the committed hostname against the deployment checker and offers to run
`scripts/check-deployment.sh <environment> <app>` (curl and jq, up to 20 minutes).
The local pins must match the reviewed revision. If DNS or TLS is pending, run the check later.
A failed check leaves the stack in place. Inspect it in Portainer before taking further action.
For the production website, defer the apex DNS change until the content and media are ready.

## check-env.sh

```bash
scripts/check-env.sh
```

For every stack under `infrastructure/` and `base/`, compares the variables its
`compose.yml` reads (`${NAME}`, `${NAME:-…}`, `${NAME:?…}`; `$$` is ignored, since it's a literal
dollar for a container's own shell) with the names its `stack.env.example` lists. It fails if
either has one the other doesn't, naming them, and prints `✓ <stack>` for each stack that agrees. The pins files under `production/` and
`staging/` must read no variables of their own.

It keeps the examples complete, which `generate-secrets.sh` and Portainer's setup both depend on.
The *Checks* workflow (`.github/workflows/checks.yml`) runs it on every pull request and on
`main`, together with `docker compose config` for every stack and `shellcheck` on these scripts.
