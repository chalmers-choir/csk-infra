# PostgreSQL

One PostgreSQL 17 server per environment, in the stack `postgres`, holds the databases of every app.
[Why one](architecture.md#why-it-is-set-up-this-way).

| App | Database |
| --- | --- |
| CSK Hub | `csk_hub` |
| Bookie | `csk_bookie` |
| Klokkylen | `csk_klokkylen` |
| Utantill | `csk_utantill` |
| Website | `csk_sangkor` |

Each database has two roles. The **owner**, named like the database, runs migrations. The **app role**, with
`_app` added, is what the running app uses. It can read and write rows, but can't change the structure or see
the migration history. Neither can open another app's database.

Apps reach the server as `csk-postgres:5432` on the network `csk-database`. It can't be reached from outside
the server.

## How databases are created

The variable `DATABASES` in the `postgres` stack lists every database and its passwords.
`scripts/secrets/generate-secrets.py` builds it from the apps' files, so never edit it by hand. Each time the stack is
deployed, the `provision` container creates what is missing and sets the passwords and permissions. It never
removes anything.

- A new app: [Add a new app](add-an-application.md).
- A new password: [Rotate a generated secret](environment.md#rotate-a-generated-secret).
- To retire a database, make a backup and remove it by hand.

## Look inside

The optional [database page](database-browser.md) uses its own restricted roles, never an app or administrator
account. It is disabled until a maintainer explicitly sets it up.

Open the console of the `postgres` container in Portainer, with `/bin/sh`:

```bash
psql -U postgres -d csk_hub
```

You are now the administrator, who can change and delete everything. To only look, or to see what the app
sees, use its role and password instead:

```bash
psql -h 127.0.0.1 -U csk_hub_app -d csk_hub
```

Prefer [the apps' own commands](maintenance.md) for changing data, since the database doesn't know the apps'
rules.

## If `provision` fails

Its log names the entry that is wrong. It checks every entry before it changes anything, and is safe to run
again. Correct the app's file in `.secrets/`, run the script and
[send the new value](environment.md#change-a-value).

If it says `password authentication failed for user "postgres"`, the administrator's password in the stack isn't
the one the server has. See below.

## Change the administrator's password

PostgreSQL reads `POSTGRES_ADMIN_PASSWORD` only the first time it starts, so changing the variable isn't
enough.

1. [Rotate the variable](environment.md#rotate-a-generated-secret) as far as the merge, and don't send it yet.
2. In the container's console, set the same password. It asks for it twice:

   ```bash
   psql -U postgres -c '\password postgres'
   ```

3. Send the variable to Portainer. `provision` should exit with code 0.

## Restarts and upgrades

When the server stops, every app does. Avoid it during a concert or while tickets are sold.

- **Within version 17:** redeploy the stack with **Re-pull image**. It takes seconds, and the apps reconnect.
- **To a new major version:** the data can't be reused directly. Stop the apps, dump every database, start the
  new version with an empty volume, and restore. Rehearse it on staging first.

## Backups

**There are no automatic backups**, so losing the server or running a bad migration loses data.
[Issue 70](https://github.com/chalmers-choir/csk-infra/issues/70) tracks this. Until then, make a backup before
anything risky, on the server:

```bash
docker exec <postgres container> pg_dump -Fc -U postgres -d csk_hub > csk_hub.dump
```

It contains personal data. Keep it encrypted, and delete it when it is no longer needed.
