# Maintenance in Portainer

Select the stack and running container, then open its console in the default working directory.
Check the image version against the deployment. Menus are available once the corresponding
application release has been deployed.

| Stack | Container | Checks |
| --- | --- | --- |
| chalmers-sangkor | app | Health, configuration, database, migration markers, content, cache and owner operations |
| csk-bookie | api | API health, bookings and performances |
| klokkylen | api | API health, accounts and catalogue changes |
| utantill | app | API health, sources and songs |

Run `bun cli.ts`. If the console has trouble redrawing, run `bun cli.ts --simple`.
Both modes expose the same operations. Use `bun cli.ts --help` for scripted forms.
The banner infers the environment from the configured public origin. Stop if the target is
unknown or inconsistent with the stack. Verify production explicitly before confirming a write.

Use `bun cli.ts health` and `bun cli.ts db check` to isolate API and database failures.
Neither proves that all migrations ran. The website's `bun cli.ts db status` checks selected
schema changes. For authoritative release status, check the matching one-shot `migrate`
container's exit code and logs. Follow [release procedures](releases.md) to apply reviewed
migrations. Keep owner credentials and the Drizzle ledger inaccessible to the runtime role.
Use the [existing Hub CLI](https://github.com/chalmers-choir/csk-hub/issues/298) separately.

## Shared services

Keep the upstream images and native read-only checks. These services span applications and
their administrative credentials have a wider scope. A menu inside either image would add
packaging work and put privileged operations alongside routine checks.

- In the PostgreSQL server container, run `pg_isready -h 127.0.0.1 -U postgres -d postgres`.
  This tests readiness. Check app access separately. See [PostgreSQL](postgres.md).
- Run `docker exec <garage-container> /garage status` on the host for cluster status.
  Use [storage procedures](storage.md) for buckets, keys and recovery. Keep keys out of console logs.

## Registering a command

Edit the local `commands` list in `cli.ts` at the image working directory. Give the operation
a stable ID, a task group and a descriptive label. Use one handler for scripted and menu
execution. Bookie, Klokkylen and Utantill use a read-only list with a `run` function.
For writes, follow the website's owner flow. Validate required arguments, allow cancellation
at each step, explain the effect and target, and require explicit confirmation with a safe
default. Never echo credentials or raw database errors.

The website uses Clack for richer prompts. Bun's readline interface covers the smaller menus
and works without cursor movement. After Portainer trials, consider extracting the common
input loop, help, exit codes and contract tests. Keep app operations and target mapping local.

## Release checklist

- Build the release image and use its default user and working directory.
- Check help without a TTY, scripted success and failure codes, and existing automation.
- In staging Portainer, try both modes, invalid input, cancellation and EOF. Check that simple
  mode has no cursor escapes. Verify production and unknown warnings with test configuration.
- Compare health, table access and migration logs. Check that declined writes have no effect
  and no sensitive values appear in errors. Test writes only on disposable fixtures.
