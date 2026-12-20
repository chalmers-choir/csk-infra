# PostgreSQL

The `postgres` stack runs one PostgreSQL 17 server for every app. Each app has its own database
and roles on it. Why it's set up this way: the [README](../README.md#how-its-set-up). First-time
setup: [setup.md](setup.md#5-the-shared-postgresql).

| Database | Owner role (migrations) | App role (runtime) | Used by |
| --- | --- | --- | --- |
| `csk_hub` | `csk_hub` | `csk_hub_app` | csk-hub: migrate, api |
| `csk_bookie` | `csk_bookie` | `csk_bookie_app` | csk-bookie: migrate, api |
| `csk_klokkylen` | `csk_klokkylen` | `csk_klokkylen_app` | klokkylen: migrate, api |
| `csk_utantill` | `csk_utantill` | `csk_utantill_app` | utantill: migrate, app |
| `csk_sangkor` | `csk_sangkor` | `csk_sangkor_app` | chalmers-sangkor: migrate, app (including its first-start build) |

Apps connect to `csk-postgres:5432` on the `csk-database` Docker network. No port is published on
the host. Only containers that use the database join that network: migrate jobs, APIs and the
apps that serve and query in one process. Web containers and Redis stay on their stack's own
network.

## Where passwords live

Use [SOPS and Portainer plan/apply](secrets-cli.md) for every change. The postgres stack's `DATABASES` variable holds every role's password, and each
app's stack holds its own (`POSTGRES_PASSWORD`, plus `POSTGRES_APP_PASSWORD` for apps with an app
role). `generate-secrets.sh` writes both sides from one value
([environment.md](environment.md#values-shared-between-stacks)). The `provision` job reads `DATABASES` on every deploy and makes the server match:

- it creates any database or role that is missing,
- sets every role's password, so a password change is a variable change,
- revokes access for everyone else and grants the app role read and write access to rows in every
  schema of the database, including schemas and tables the owner creates later (Klokkylen keeps
  its tables in a `klokkylen` schema). The exception is `drizzle`, which holds the migration
  ledger: `provision` creates that schema itself, so the app role never gets access to it.

It never drops anything. To retire a database, back it up, then drop it by hand.

The owner and app roles can't create databases or roles, and can't connect to another app's
database. The app role can't change the schema or read the migration ledger. The cluster
superuser `postgres` (`POSTGRES_ADMIN_PASSWORD`) is for `provision` and operators only.

## If `provision` fails

Its log names the entry. A malformed entry (a database name that isn't
lowercase letters, digits and underscores; a password shorter than 32 hex digits; more than three
fields) fails before anything changes. Fix the variable and update the stack; `provision` is safe
to run again.

## Give an app a database

`scripts/generate-secrets.sh` rebuilds `DATABASES` from the app files on every run, so an entry
typed into the variable by hand is dropped the next time it runs. Add the app there instead:

1. **In `scripts/generate-secrets.sh`:** add the app to the stack list at the top with its
   database, named `csk_<app>`.
2. **In the app's `stack.env.example`:** `POSTGRES_PASSWORD`, plus `POSTGRES_APP_PASSWORD` if the
   app runs migrations as a separate job and its server can do with read and write access to rows.
   Without an app password the entry has no `<database>_app` role.
3. **Run the script** (and with `--staging`), then update the postgres stack with the new
   `DATABASES`. `provision` logs `Ready: <database>`.
4. In the app's Compose file, join the `csk-database` network (external) with the services that
   query the database, give `migrate` the other stacks' `entrypoint: *wait-for-db`, and connect to
   `postgres://<database>:<owner password>@csk-postgres:5432/<database>`; the app role is
   `<database>_app`.

## Rotate a password

Empty the password in the app's `.secrets` file and rerun `scripts/generate-secrets.sh`: it
generates a new one and rebuilds `DATABASES`. Update the postgres stack first: the role now has the
new password and the app can't connect until its stack has it too. Then apply the app's plan.
Expect a minute of failed connections between the two; do it at a quiet time.

## Connect by hand

In Portainer, open the `postgres` container's **Console** (`/bin/sh`), then
`psql -U postgres -d csk_hub`. To act as an app would, use its role:
`psql -h 127.0.0.1 -U csk_hub_app -d csk_hub` and enter its password.

## Upgrades and outages

Every app depends on this server: when it stops, every app's API stops working, and an app
stack deployed meanwhile fails at `migrate`, after it waits two minutes. Plan around that:

- **Minor versions** (17.x): the `postgres:17-alpine` tag moves. Pull and redeploy the stack at a
  quiet time; the restart takes seconds, and apps reconnect on their own or after a restart.
- **Major versions** (18): not an in-place change. Dump every database, start a new volume with
  the new image, restore, and switch over, with every app down meanwhile. Rehearse it first.
- **Restarting the stack** restarts every app's database connection. Avoid it during a concert or
  ticket sale.

## Backups: next step

Not set up yet. The volume is persistent, but it isn't a backup: a lost host or a bad migration
loses the data. The plan:

- A `backup` service in this stack, on `csk-database`, running `pg_dump -Fc` per database on a
  schedule, encrypted and copied off the host, with an agreed retention.
- Roles and grants come back from `provision`, so per-database dumps are enough to restore one
  app. `pg_dumpall --globals-only` is a cheap extra for a full rebuild.
- A restore rehearsal into a scratch database, timed, before Bookie sells real tickets. Evaluate
  WAL archiving and point-in-time recovery before payments and purchases go live.
- The storage stack's volumes, which hold every app's files, need backing up alongside.

Until then, dump by hand before risky changes:
`docker exec <postgres container> pg_dump -Fc -U postgres -d <database> > <database>.dump`.
