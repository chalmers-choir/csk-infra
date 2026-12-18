# PostgreSQL

The `postgres` stack runs one PostgreSQL 17 server for every app. Each app has its own database
and roles on it. Why: [ADR 3](../docs/adr/0003-shared-postgres.md).

| Database | Owner role (migrations) | App role (runtime) | Used by |
| --- | --- | --- | --- |
| `csk_hub` | `csk_hub` | `csk_hub_app` | csk-hub: migrate, api |
| `csk_bookie` | `csk_bookie` | `csk_bookie_app` | csk-bookie: migrate, api |
| `csk_klokkylen` | `csk_klokkylen` | none yet | klokkylen: migrate and api |
| `csk_utantill` | `csk_utantill` | none yet | utantill: app (it migrates when it starts) |
| `csk_sangkor` | `csk_sangkor` | none yet | chalmers-sangkor: migrate and app |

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
- revokes access for everyone else and grants the app role read and write access to rows in the
  public schema, including tables the owner creates later.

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
2. **Variables.** Fill in [stack.env.example](../infrastructure/postgres/stack.env.example):
   `POSTGRES_ADMIN_PASSWORD` and one `DATABASES` entry per app, each password from
   `openssl rand -hex 32`. Keep them in `.secrets/postgres.env` (gitignored) and a password
   manager. Copy each app's passwords into that app's stack variables.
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

The change that introduced this stack also points all five app stacks at it, so merging it
redeploys all of them on Portainer's next poll. Prepare first, so they find their databases:

1. Do **First setup** above, but create the `postgres` stack from the change's branch
   (Repository reference `refs/heads/<branch>`) with GitOps updates off, since `main` doesn't have
   the file yet.
2. In each app stack, set the new variables from its `stack.env.example`:
   - csk-hub, klokkylen, utantill, chalmers-sangkor: `POSTGRES_PASSWORD` stays the same name.
     Either copy each stack's current value into its `DATABASES` entry, or put a new one in both.
   - csk-bookie: set `POSTGRES_PASSWORD` to the `csk_bookie` owner password and add
     `POSTGRES_APP_PASSWORD`; remove `CSK_MIGRATOR_PASSWORD` and `CSK_API_PASSWORD`.

   Don't redeploy the app stacks yet; the old Compose files ignore the new values.
3. Move any data worth keeping (next section).
4. Merge. Each app stack redeploys, waits for `csk-postgres`, migrates and starts. Check each as
   in [portainer-setup.md](portainer-setup.md) step 8.
5. Point the `postgres` stack at `refs/heads/main` and turn GitOps updates on.
6. After a week or two, remove the old `<stack>_postgres_data` volumes.

## Move an app's existing data

The app stacks used to run their own PostgreSQL. Their old volumes (`<stack>_postgres_data`) stay
after the stack stops using them: Docker doesn't delete a volume a Compose file no longer names.
Most stacks hold no data or only test data. If so, skip this: the app starts on an empty database
and migrate creates the schema, as on a fresh install.

To keep data, move it **before** merging the change that points the stack at `csk-postgres`, while
the old database still runs. On the host, for each app with data:

1. **Stop the app** so nothing writes during the move: in Portainer, stop the stack's api or app
   container, but leave its old database running.
2. **Dump** from the old database container:

   | Stack | Old container | User | Database |
   | --- | --- | --- | --- |
   | csk-hub | `csk-hub-postgres-1` | `csk_hub` | `csk_hub` |
   | csk-bookie | `csk-bookie-postgres-1` | `postgres` | `csk_bookie` |
   | klokkylen | `klokkylen-db-1` | `klokkylen` | `klokkylen` |
   | utantill | `utantill-db-1` | `utantill` | `utantill` |
   | chalmers-sangkor | `chalmers-sangkor-db-1` | `site` | `site` |

   ```bash
   docker exec csk-hub-postgres-1 pg_dump -Fc -U csk_hub -d csk_hub > csk_hub.dump
   ```

   Check the container names under **Containers** first; Portainer may name them differently.
3. **Restore** into the new database as its owner, without the old roles and grants:

   ```bash
   docker run --rm -i --network csk-database -e PGPASSWORD=<owner password> postgres:17-alpine \
     pg_restore -h csk-postgres -U csk_hub -d csk_hub --no-owner --no-privileges --exit-on-error < csk_hub.dump
   ```

   The new database must be empty (provisioned, no app deployed against it yet). The dump includes
   the migration ledger, so the app's migrate job carries on where it left off.
4. **Update the postgres stack**, so `provision` grants the app role access to the restored
   tables.
5. **Merge** the change. The app starts against `csk-postgres` with its data. Check sign-in and
   one real workflow.
6. **Keep the old volume** for a week or two, then remove it under **Volumes**
   (`<stack>_postgres_data`) and delete the dump file, which holds personal data.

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
