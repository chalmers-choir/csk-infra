# Inspect a database with psql

Open [Portainer](https://portainer.chs.se), select the intended environment's PostgreSQL stack,
then open the **postgres** container's console with `/bin/sh`.

| Environment | Stack |
| --- | --- |
| DEV | `postgres-dev` |
| Staging | `postgres-staging` |
| Production | `postgres` |

See [PostgreSQL](postgres.md) for the database and role names. Verify the **stack name** in
Portainer before connecting: the database names are the same in every environment.

## Inspect data

Use the application role with its password from the matching environment's encrypted settings.
Pass the password when prompted, not in a command or URL:

```sh
psql -h 127.0.0.1 -U csk_hub_app -d csk_hub -W
```

For inspection, start a read-only transaction:

```sql
\conninfo
BEGIN READ ONLY;
\dt
-- Run your SELECT queries here.
ROLLBACK;
\q
```

Only use the administrator when necessary (`psql -U postgres -d csk_hub`).
The administrator can change any database object. Do not share query output containing personal data.

## Change data

Prefer [application maintenance commands](maintenance.md), which enforce the app's rules.
For a necessary manual change, first [back up the database](postgres.md#backups) and rehearse on staging.
Confirm the target, review the exact SQL and use a transaction:

```sql
\conninfo
BEGIN;
-- Inspect the affected rows before and after the reviewed change.
ROLLBACK;
```

Only replace `ROLLBACK` with `COMMIT` once the result is correct. Never run an unreviewed write
in production. Close the console when finished.
