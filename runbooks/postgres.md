# PostgreSQL

The `postgres` stack runs one PostgreSQL 17 server for every app. Each app has its own database
and roles on it. Why: [ADR 3](../docs/adr/0003-shared-postgres.md).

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

Only in Portainer. The postgres stack's `DATABASES` variable holds every role's password, and each
app's stack holds its own (`POSTGRES_PASSWORD`, plus `POSTGRES_APP_PASSWORD` for apps with an app
role). The `provision` job reads `DATABASES` on every deploy and makes the server match:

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

## First setup

Do this before deploying or redeploying any app stack. The app stacks no longer run their own
PostgreSQL, so an app deployed first waits two minutes for `csk-postgres`, then stops at its
`wait-for-db` container.

1. **Volume and network**, once per host. In Portainer:
   - **Volumes → Add volume**, name `csk-postgres-data`, driver `local`.
   - **Networks → Add network**, name `csk-database`, driver `bridge`, **Isolated network** on.
     It's internal: containers on it reach each other, not the internet.

   Or on the host:

   ```bash
   docker volume create csk-postgres-data
   docker network create --internal csk-database
   ```

   The stack only references them, so removing or redeploying it can't delete the data.
2. **Variables.** `scripts/generate-secrets.sh` writes `.secrets/postgres.env`, with
   `POSTGRES_ADMIN_PASSWORD` and a `DATABASES` entry per app whose passwords match each app's own
   file ([from-scratch.md](from-scratch.md)). By hand: fill in
   [stack.env.example](../infrastructure/postgres/stack.env.example), each password from
   `openssl rand -hex 32`, and copy each app's passwords into that app's stack variables. Keep a
   copy in the password manager.
3. **Stack.** As in [portainer-setup.md](portainer-setup.md) step 4: name `postgres`, Compose path
   `infrastructure/postgres/compose.yml`.
4. **Check.** `postgres` is healthy. `provision` exits with code 0 and its log ends with
   `Provisioned: csk_hub csk_bookie …`, one name per entry.

If `provision` fails, its log names the entry. A malformed entry (a database name that isn't
lowercase letters, digits and underscores; a password shorter than 32 hex digits; more than three
fields) fails before anything changes. Fix the variable and update the stack; `provision` is safe
to run again.

## Give an app a database

1. Add `<database>,<owner password>` to `DATABASES`, or
   `<database>,<owner password>,<app password>` if the app runs migrations as a separate job and
   its server can do with read and write access to rows. Name the database `csk_<app>`.
2. **Update the stack.** `provision` logs `Ready: <database>`.
3. In the app's Compose file, join the `csk-database` network (external) with the services that
   query the database, add a `wait-for-db` service like the other stacks', and connect to
   `postgres://<database>:<owner password>@csk-postgres:5432/<database>`; the app role is
   `<database>_app`.

## Rotate a password

Change it in `DATABASES` and update the postgres stack: the role now has the new password and the
app can't connect until its stack has it too. Then change it in the app's stack and update that.
Expect a minute of failed connections between the two; do it at a quiet time.

## Connect by hand

In Portainer, open the `postgres` container's **Console** (`/bin/sh`), then
`psql -U postgres -d csk_hub`. To act as an app would, use its role:
`psql -h 127.0.0.1 -U csk_hub_app -d csk_hub` and enter its password.

## Switch the existing stacks over (once)

The app stacks used to run their own PostgreSQL. None of them holds data worth keeping, so the
switch is a teardown and a fresh start, not a migration. Every app is down from step 1 to step 5.

1. **Remove each app stack and its volumes** in Portainer: csk-hub, csk-bookie, klokkylen,
   utantill and chalmers-sangkor. **Stacks →** select the stack **→ Remove**. Then under
   **Volumes**, remove what they leave behind: `<stack>_postgres_data`, plus csk-hub's
   `redis_data` and utantill's `blobs`. Leave the `storage` stack alone.
2. **Merge** the change that adds this stack. With the app stacks gone, nothing redeploys.
3. **First setup** above: create the volume and network, then deploy the `postgres` stack from
   `refs/heads/main` with one `DATABASES` entry per app.
4. **Recreate each app stack** as in [portainer-setup.md](portainer-setup.md) steps 4 and 8, with
   the variables from its `stack.env.example`. Copy each app's passwords from its `DATABASES`
   entry. Bookie's variables changed: `POSTGRES_PASSWORD` is now the `csk_bookie` owner password,
   `POSTGRES_APP_PASSWORD` is new, and `CSK_MIGRATOR_PASSWORD` and `CSK_API_PASSWORD` are gone.
   Utantill's `POSTGRES_APP_PASSWORD` is new too.
5. **Check** each stack: `wait-for-db` and `migrate` exit with code 0, building the schema in the
   empty database, then the app starts.
6. **Recreate what lived in the old databases.** Recreate csk-hub first: it needs its first admin
   again ([portainer-setup.md](portainer-setup.md) step 6). Hub's OIDC clients went with its
   database, so create each app's client again under **Admin → OIDC clients**. Then update the
   client ID and secret in each app's stack.

## Upgrades and outages

Every app depends on this server: when it stops, every app's API stops working, and an app
stack deployed meanwhile fails at `wait-for-db`. Plan around that:

- **Minor versions** (17.x): the `postgres:17-alpine` tag moves. Pull and redeploy the stack at a
  quiet time; the restart takes seconds, and apps reconnect on their own or after a restart.
- **Major versions** (18): not an in-place change. Dump every database, start a new volume with
  the new image, restore, and switch over, with every app down meanwhile. Rehearse it first.
- **Restarting the stack** restarts every app's database connection. Avoid it during a concert or
  ticket sale.

## Backups: next step

Not set up yet. The volume is persistent, but it isn't a backup: a lost host or a bad migration
loses the data. The plan, following liamcco/csk-hub#16:

- A `backup` service in this stack, on `csk-database`, running `pg_dump -Fc` per database on a
  schedule, encrypted and copied off the host, with an agreed retention.
- Roles and grants come back from `provision`, so per-database dumps are enough to restore one
  app. `pg_dumpall --globals-only` is a cheap extra for a full rebuild.
- A restore rehearsal into a scratch database, timed, before Bookie sells real tickets. Evaluate
  WAL archiving and point-in-time recovery before payments and purchases go live.
- Utantill's `blobs` volume and the storage stack's volumes need backing up alongside.

Until then, dump by hand before risky changes:
`docker exec <postgres container> pg_dump -Fc -U postgres -d <database> > <database>.dump`.
