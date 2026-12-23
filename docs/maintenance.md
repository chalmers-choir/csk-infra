# App consoles

Each app has a menu for checking it and repairing its data, inside its own container. It follows the app's rules,
so prefer it to changing the database directly.

1. In Portainer, open the stack and then the console of the container in the table.
2. Run `bun cli.ts`. If the menu looks broken, run `bun cli.ts --simple`.
3. **Check the environment at the top** before you change anything.

| Stack | Container | What you can do |
| --- | --- | --- |
| `chalmers-sangkor` | `app` | Check settings, database and content, clear the cache, manage owners |
| `csk-bookie` | `api` | Look at bookings and performances |
| `klokkylen` | `api` | Look at accounts and changes to the catalogue |
| `utantill` | `app` | Look at songs, storage and lost archives |

`bun cli.ts --help` lists the same commands for use in scripts.

CSK Hub has [its own tool](https://github.com/chalmers-choir/csk-hub/blob/master/docs/operations/database.md#in-a-deployment),
`bun cli.js` in the `api` container.

## If it says that the target is unknown

The menu recognizes the environment by the app's public address. It refuses to change anything if it doesn't
recognize it, which is always the case on dev. If you are sure where you are, run the command with
`--allow-unknown-target --yes`.

## Checking a migration

`bun cli.ts health` and `bun cli.ts db check` show whether the app and its database answer, but not whether every
migration ran. For that, look at the `migrate` container: it should have exited with code 0.

## Adding a command

Commands live in each app's `cli.ts`, and the menu comes from the
[maintenance package](https://github.com/chalmers-choir/csk-shared/tree/main/packages/maintenance), whose README
explains how to add one.
