# Maintenance in Portainer

Select the stack and running container, then open its console in the default working directory.
Check the image version against the deployment. Menus are available once the corresponding
application release has been deployed.

| Stack | Container | Checks |
| --- | --- | --- |
| chalmers-sangkor | app | Health, configuration, database, migration markers, content, cache and owner operations |
| csk-bookie | api | API health, bookings and performances |
| klokkylen | api | API health, accounts and catalogue changes |
| utantill | app | API health, sources and songs, storage use and lost archives |

Run `bun cli.ts`. If the console has trouble redrawing, run `bun cli.ts --simple`.
Both modes expose the same operations. Use `bun cli.ts --help` for scripted forms.
The banner infers the environment from the configured public origin. Stop if the target is
unknown or inconsistent with the stack. Verify production explicitly before confirming a write.

Writes are blocked while the target is unknown, which includes the shared dev server. Correct
the origin setting if it is wrong. If the target is right, run the scripted command with
`--allow-unknown-target --yes`.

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

The four apps use [@chalmers-choir/maintenance](https://github.com/chalmers-choir/csk-shared/tree/main/packages/maintenance).
Its README covers registration, arguments, confirmation, exit codes and upgrades. Add commands to
the app's `cli.ts`, and keep database queries, host lists and privileged job instructions there.

Each application adopts a new package version through its own release.

## Release checklist

- Build the release image and use its default user and working directory.
- Check help without a TTY, scripted success and failure codes, and existing automation.
- In staging Portainer, try both modes, invalid input, cancellation and EOF. Check that simple
  mode has no cursor escapes. Verify production and unknown warnings with test configuration.
- Compare health, table access and migration logs. Check that declined writes have no effect
  and no sensitive values appear in errors. Test writes only on disposable fixtures.
