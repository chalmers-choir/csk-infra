# Environment variables

How the stacks' variables work: where each name and value lives, where values come from, which
values must match between stacks, how a variable is added or removed, and what checks them. One
stack's variables and what each means are in its `stack.env.example`; every secret's lifecycle is
in [credentials.md](credentials.md).

## Names in Git, values in Portainer

Every variable lives in two places, kept apart on purpose because this repository is public:

```text
NAMES (public Git)                               VALUES (never in Git)

base/<app>/compose.yml     reads ${NAME}         scripts/generate-secrets.sh
<stack>/stack.env.example  lists NAME=             │ writes
          │                                        ▼
          │ CI: check-env.sh                     .secrets/<stack>.env  ──▶ password manager
          │ (the two lists match)                  │ "Load variables from .env file"
          ▼                                        ▼
merge to main ──▶ Portainer polls (5 min) ──▶ the Portainer stack's environment
                                │
                                ▼
                 docker compose fills each ${NAME} from the stack's environment
                                │
                                ▼
                 containers start, and check their own settings
```

- **The names** are in each stack's `compose.yml`, which reads them, and its `stack.env.example`,
  which lists every one with a comment saying where its value comes from. Infrastructure stacks
  keep both files in `infrastructure/<stack>/`, apps in `base/<app>/`. The pins files under
  `production/` and `staging/` read no variables.
- **The values** are only in the Portainer stack, the maintainers' password manager, and the
  gitignored `.secrets/` folder on the machine that ran `generate-secrets.sh`.
- **They first meet when Portainer deploys.** Nothing compares them before a merge.

Values in Portainer are plain text: anyone who can open the stack, read `portainer.db` or run
`docker inspect` on the host can read them.

## Three kinds of variable

| Kind | Example | Source of truth | Lives in |
| --- | --- | --- | --- |
| **Runtime** | `MOLLIE_LIVE_API_KEY`, `PUBLIC_HOST` | the app's config code and its `.env.example` | the Portainer stack, declared in the stack's `compose.yml` and `stack.env.example` |
| **Wired by this repository** | `DATABASE_URL` built from `POSTGRES_PASSWORD`, `BOOKIE_ORIGIN` from `PUBLIC_HOST`, `S3_BUCKET` | `compose.yml` here | the Portainer stack (the ingredients, such as passwords) and `compose.yml` (the rest) |
| **Build time** | Hub's `VITE_VAPID_PUBLIC_KEY` | the app's release workflow (`build-args`) | the app repository's Actions variables, baked into the image |

A build-time value changes only with a new release of the app, never in Portainer.

## Where each value comes from

`scripts/generate-secrets.sh` writes `.secrets/<stack>.env` from each `stack.env.example`, line for
line. For each variable it keeps the value already in the file, so running it again never changes
a password in use. An empty variable gets, in order of preference, staging's value (with
`--staging`), the example's default, or a generated secret. Everything else stays empty and is
listed at the end for you to fill in. The exact formats are in the
[scripts README](../scripts/README.md#generate-secretssh).

| Source | Examples | Who fills it in |
| --- | --- | --- |
| **Generated** | database passwords, `BETTER_AUTH_SECRET`, Garage secrets, S3 keys, Hub's VAPID pair, Klokkylen's keys | the script, once |
| **Rebuilt every run** | the postgres stack's `DATABASES`, the storage stack's `STORAGE_BUCKETS` | the script, from the app files ([below](#values-shared-between-stacks)) |
| **Default in the example** | `PUBLIC_HOST`, `S3_ENDPOINT`, `TICKET_SUPPORT_EMAIL` | the example; change it only to override |
| **Staging only** | `DATABASE_NETWORK`, `TRAEFIK_ROUTER`, `POSTGRES_VOLUME` (empty in production) | the script, with `--staging` |
| **From outside** | Hub sign-in clients, Mollie keys, SMTP logins, PostHog, `TRUSTED_PROXIES` | you, from the account or command the example's comment names |

Copy each written file to the password manager, then load it into its stack in Portainer.

## Values shared between stacks

Some values must be equal in two places. The script writes both sides from one value, so make
every change in `.secrets` and rerun it rather than editing one side in Portainer:

| Value | Written in | Repeated in |
| --- | --- | --- |
| An app's database passwords | the app's `POSTGRES_PASSWORD` and `POSTGRES_APP_PASSWORD` | the postgres stack's `DATABASES` |
| An app's S3 key | the app's `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` | the storage stack's `STORAGE_BUCKETS` |
| Hub's VAPID public key | csk-hub's `VAPID_PUBLIC_KEY` | `liamcco/csk-hub`'s `VAPID_PUBLIC_KEY` Actions variable, built into Hub's web image |

To change a database password or S3 key: empty it in the app's `.secrets` file, rerun the script,
update the **infrastructure stack first** (postgres or storage), then the app's stack. Between the
two the app can't connect for a minute. Details: [postgres.md](postgres.md#rotate-a-password) and
[storage.md](storage.md#change-or-remove-access). A new VAPID pair needs a Hub release first
([scripts README](../scripts/README.md#hubs-vapid-pair)).

`DATABASES` and `STORAGE_BUCKETS` are rebuilt from the app files on every run, so an entry typed
into them by hand is dropped. A new app gets its database and bucket through the script
([postgres.md](postgres.md#give-an-app-a-database), [storage.md](storage.md#give-an-app-a-bucket)).

## Adding, changing or removing a variable

The app repository says what the app reads; the deployment PR here brings production in line, in
the same change that pins the release.

1. **In the app's PR:** update its config code and `.env.example`, and add a changelog entry under
   *Before upgrading* that names the variable, says whether it's required, gives its default, and
   says where the value comes from.
2. **In the deployment PR here**, whose *Variables* line lists what changed, push a commit before
   merging that:
   - adds or changes the variable in `base/<app>/compose.yml`: `${NAME:?Set NAME}` for a required
     one, so a missing value fails the deploy instead of starting a broken app, or
     `${NAME:-default}` for an optional one;
   - adds it to `stack.env.example` with a comment saying where its value comes from, and staging's
     value if it differs;
   - if it's a random secret, adds it to the script's `fill` function.

   Running *Propose deployment* again for the same version force-pushes its branch and drops this
   commit, so add it after the PR has settled, or merge the configuration change in its own PR
   first.
3. **Locally:** pull, rerun `scripts/generate-secrets.sh` (and with `--staging`), fill in anything
   empty, and save it to the password manager.
4. **In Portainer, before merging:** add the variable to the stack's environment without
   redeploying. Then merge.
5. **Removing a variable:** only after the release that stops reading it is deployed, remove it
   from `compose.yml` and `stack.env.example`. The next script run drops it from your `.secrets`
   file; remove it from the Portainer stack by hand.

A build-time variable changes in the app repository instead: set the Actions variable, then
release.

## What checks variables

In the order they run:

| Check | When | Catches | Misses |
| --- | --- | --- | --- |
| *Variables* line on the deployment PR | a release is proposed | names added or removed in the app's `.env.example`, `deploy/.env.example` or `deploy/stack.env.example` since the version production runs | it only reports; a variable the app reads but left out of its example; a changed meaning |
| `scripts/check-env.sh` in CI | every PR and `main` | a name `compose.yml` reads that `stack.env.example` doesn't list, or the reverse; a pins file that reads variables | values |
| `${NAME:?…}` in `compose.yml` | Portainer deploys | a required value that is missing or empty: the deploy fails with its message and the old version keeps running | wrong values; optional variables, which become empty |
| `provision` and `setup` jobs | postgres or storage deploys | malformed `DATABASES` or `STORAGE_BUCKETS` entries, before anything changes | whether they match the app stacks |
| The app's own checks | its container starts, after `migrate` | invalid values and incomplete combinations, such as a Hub sign-in client with no secret | depends on the app: some turn a feature off with a warning instead |

Nothing checks that Portainer has a value before a merge, which is why step 4 above comes first.
[Issue 40](https://github.com/chalmers-choir/csk-infra/issues/40) proposes checking stacks against
a list each app publishes.

## Staging

`scripts/generate-secrets.sh --staging` writes `.secrets/<stack>-staging.env` with its own value
for every secret and staging's hosts and names filled in. Two values are copied from production:
Hub's VAPID pair, because both environments run the same web image, and `TRUSTED_PROXIES`, the same
Traefik network. What else differs per stack, such as Hub clients registered in staging Hub and no
live Mollie key, is in [staging.md](staging.md#set-up-each-apps-staging-stack).
