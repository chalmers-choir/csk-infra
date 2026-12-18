# 3. Apps share one PostgreSQL server, with a database and roles of their own

**Status:** Proposed · 2026-12-18

## Context

Each app stack started with a PostgreSQL container of its own: five servers, five volumes, and
five sets of upgrades, backups and monitoring to come. liamcco/csk-hub#16 planned one shared
PostgreSQL 17 under `infrastructure/`, with a database per app, and left it for later.

Later is more expensive. The stacks hold no data worth keeping yet, so switching now means
removing them and starting fresh; once Bookie sells tickets and Hub holds members, the same move
needs a data migration and a downtime plan per app. Backups (still to do) are also simpler to build once, against one server.

The options we weighed:

- **A PostgreSQL container per app** (today). Upgrades, restarts and resource limits are
  independent, and an app's database can't be reached from another stack at all. Every backup,
  upgrade and alert is five times the work, and each server reserves its own memory.
- **One server, a schema per app in one database.** One connection string, but a restore brings
  back every app at once, migration ledgers and table names collide, and cross-app queries become
  easy to write by accident.
- **One server, a database and roles per app.** One thing to back up, upgrade and monitor. Each
  app still restores, migrates and could move to a server of its own independently.

## Decision

Run one PostgreSQL 17 server as the `postgres` stack (`infrastructure/postgres/`). Every app that
needs a database follows the same convention:

- **A database per app**, named `csk_<app>`: `csk_hub`, `csk_bookie`, `csk_klokkylen`,
  `csk_utantill`, `csk_sangkor`. Roles are cluster-wide, so they carry the database's name too.
- **An owner role named after the database.** It owns the database and its schema and runs the
  app's migrations. It can't create databases or roles, and nobody else can connect.
- **An app role `<database>_app`** where the app migrates in a separate job: it reads and writes
  rows in every schema of its database, including schemas and tables the owner creates later. It
  can't change the schema or read the migration ledger (drizzle's `drizzle` schema). Hub, Bookie,
  Klokkylen and Sångkör have one. Utantill runs its migrations when it starts, so it uses the owner
  role until it has a migrate job of its own.
- **Databases are declared, not clicked.** Each is an entry in the stack's `DATABASES`. A
  `provision` job creates whatever is missing and sets every password and grant on every deploy.
  It never drops anything. Passwords live only in Portainer: in `DATABASES` and in the app's own
  stack.
- **Apps own their schema, not the server.** No app creates roles or grants access in its
  migrations. Hub stops passing `POSTGRES_RUNTIME_URL` to its migrate job, and Bookie's
  `init-db.sh` roles (`csk_migrator`, `csk_api`) become `csk_bookie` and `csk_bookie_app`.
- **A private network.** Apps reach the server as `csk-postgres:5432` on the external, internal
  network `csk-database`. Only the containers that query the database join it. No port is
  published.
- **The volume and the network are created by hand**, once, and the stack only references them,
  so removing or redeploying a stack never deletes data.
- **Each app stack waits for the server** with a `wait-for-db` job, because Compose can't depend
  on another stack's service. If the server doesn't answer within two minutes, the app doesn't
  start, and says why.
- **Local development stays self-contained.** Each app's own development Compose keeps its own
  PostgreSQL.

## Consequences

- **Shared outages and upgrades.** Restarting, upgrading or losing the server stops every app at
  once. Minor upgrades are a restart; a major upgrade (18) needs a dump and restore with every app
  down. Schedule them away from concerts and ticket sales.
- **Shared resources.** One app's heavy query or connection leak slows or blocks the others.
  `max_connections` (100 by default) is a budget across all apps, and there are no per-app
  limits yet.
- **Weaker isolation than separate servers.** Isolation rests on PostgreSQL roles and grants, not
  separate processes, and every database-using container shares the `csk-database` network, so
  those containers can also reach each other. A network per app, each attached to the server, is
  the stronger option if that matters.
- **The postgres stack deploys first.** A fresh host needs the volume, network and stack before any
  app, and every new app needs a `DATABASES` entry before its first deploy.
- **Backups become one job** over the databases on one server (still to do, liamcco/csk-hub#16).
  Until then the volume is the only copy.
- **Moving an app to its own server later** is a dump, a restore and a new connection string.
