# App consoles

Each app has a menu in its own container. All of them check that the app works, and some can also repair
things. A menu follows the app's rules, so prefer it to changing the database directly.

1. In Portainer, open the stack and then the console of the container in the table.
2. Run `bun cli.ts`. If the menu looks broken, run `bun cli.ts --simple`.
3. **Check the environment at the top** before you change anything.

| Stack | Container | What you can do |
| --- | --- | --- |
| `chalmers-sangkor` | `app` | Check settings, database and content, clear the cache, manage owners |
| `csk-hub` | `api` | Check the database, Redis, email and push, create the choirs and groups, manage admins |
| `csk-bookie` | `api` | Check the app and its database |
| `klokkylen` | `api` | Check the app, its database and storage, and find missing receipt images |
| `utantill` | `app` | Check the app, its database and storage, and find lost archives |

`bun cli.ts --help` lists the same commands for use in scripts.

## If it says that the target is unknown

The menu recognizes the environment by the app's public address. It refuses to change anything if it doesn't
recognize it, which is always the case on dev. If you are sure where you are, run the command with
`--allow-unknown-target --yes`.

## Checking a migration

`bun cli.ts health` and `bun cli.ts db check`, or `bun cli.ts diagnostics` in Hub, show whether the app and its
database answer, but not whether every migration ran. For that, look at the `migrate` container: it should have
exited with code 0.

## Adding a command

Commands live in each app's `cli.ts`, and the menu comes from the
[maintenance package](https://github.com/chalmers-choir/csk-shared/tree/main/packages/maintenance), whose README
explains how to add one.
