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

The four apps use [@chalmers-choir/maintenance](../maintenance/index.ts).
Call `maintenance(appName, target, commands)` and assign its result to `process.exitCode`.
Use `targetLabel(origin, productionHosts, stagingHost)` for exact hostname matching.
The package uses Clack on a TTY and line input for `--simple`. Without a TTY or arguments it prints help.

Register each operation in the app's `cli.ts` with a stable `id`, task `group`, operator-facing
`label` and `run` handler. Return a numeric exit code or resolve without a value for success.
Throwing reports a generic failure and exits 1. Invalid scripted arguments exit 2.
For writes, supply an `effect` describing the change. The menu asks for confirmation and
scripts must pass a trailing `--yes`. Use `argument` for one non-secret positional value
with a name, prompt message and validator. The confirmation echoes that value.
Keep database queries, host lists and privileged job instructions in each app.

## Installing and upgrading the shared package

The repository root is a private Bun package installed directly from public GitHub source.
Use an exact release tag in each app's `package.json`, for example

```json
{
  "dependencies": {
    "@chalmers-choir/maintenance": "github:chalmers-choir/csk-infra#maintenance-v0.1.0"
  }
}
```

To upgrade, change the tag and run `bun install` from the app's workspace root.
Bun 1.4.5 records the abbreviated annotated tag object ID and an archive integrity hash in
`bun.lock`. Check both the tag and its target with
`git ls-remote https://github.com/chalmers-choir/csk-infra.git 'refs/tags/maintenance-v0.1.0*'`.
For v0.1.0 the tag ID starts with `0c46cf9` and the `^{}` line shows commit `08d6d8c`.
Commit both files together. Use `bun install --frozen-lockfile` in CI and image builds.

To release a new version, update the root `package.json` version with the package changes.
On the reviewed, merged commit, run `bun install --frozen-lockfile` and `bun test maintenance`.
Create an annotated tag matching that version with `git tag -a maintenance-vX.Y.Z -m "Maintenance CLI vX.Y.Z"`
and push it with `git push origin refs/tags/maintenance-vX.Y.Z`. Never move or reuse a
published tag. Release fixes under a new version.

## Release checklist

- Build the release image and use its default user and working directory.
- Check help without a TTY, scripted success and failure codes, and existing automation.
- In staging Portainer, try both modes, invalid input, cancellation and EOF. Check that simple
  mode has no cursor escapes. Verify production and unknown warnings with test configuration.
- Compare health, table access and migration logs. Check that declined writes have no effect
  and no sensitive values appear in errors. Test writes only on disposable fixtures.
