# Database backups

The `backups` stack dumps every database on the shared PostgreSQL once a day, encrypts the dumps and stores them outside GUD's host with [restic](https://restic.net). Until someone creates the stack, there are no scheduled backups.

It does not cover Garage, which holds uploaded files ([storage.md](storage.md#backups)). A database restored without its files points at files that are missing.

At most a day of changes can be lost. That is too much for ticket payments, so evaluate point-in-time recovery before Bookie takes them ([#70](https://github.com/chalmers-choir/csk-infra/issues/70)).

## Set it up

1. Decide who owns backups and gets told when they fail, and whether the retention in `stack.env.example` is right. Personal data that a member deletes stays in backups until they expire.
2. Create a bucket at a provider other than GUD, with a key limited to that bucket. Turn on versioning or object lock if the provider has it, so that a stolen key can't erase the backups.
3. Fill in `.secrets/backups.env` from `infrastructure/backups/stack.env.example`. `scripts/generate-secrets.sh` doesn't write this file. Save `RESTIC_PASSWORD` in the password manager too.
4. Encrypt and commit it with [the secrets CLI](secrets-cli.md), then create the stack as in [setup.md](setup.md#4-how-to-create-a-stack), named `backups`, with Compose path `infrastructure/backups/compose.yml`.
5. The first backup starts at once. Wait until `upload` is healthy and logs `Backed up`, then rehearse a restore.

`upload` becomes unhealthy when the last good backup is older than 26 hours. Nothing sends an alert yet ([#79](https://github.com/chalmers-choir/csk-infra/issues/79)), so look at it in Portainer regularly.

## Rehearse a restore

Do this after setting up, after each PostgreSQL major version, and at least twice a year. It doesn't touch the live databases. Note how long it takes.

In the `upload` container's console, fetch the latest backup:

```sh
restic snapshots
restic restore latest --host csk --tag postgres --target /backups/restore
```

In the `dump` container's console, restore one database under another name and look at it:

```sh
cd "$(dirname "$(find /backups/restore -name csk_utantill.dump)")"
createdb -O csk_utantill restore_test
pg_restore --exit-on-error -d restore_test csk_utantill.dump
psql -d restore_test -c 'SELECT count(*) FROM songs'
```

Then clean up:

```sh
dropdb restore_test
rm -rf /backups/restore
```

## Restore for real

1. Stop the app's stack, so nothing writes.
2. Restore as above into a new database, for example `csk_utantill_restored`, and check it.
3. Swap the names and keep the damaged database until you are sure:

   ```sh
   psql -d postgres -c 'ALTER DATABASE csk_utantill RENAME TO csk_utantill_damaged'
   psql -d postgres -c 'ALTER DATABASE csk_utantill_restored RENAME TO csk_utantill'
   ```

4. Redeploy the postgres stack. `provision` sets the passwords and access again.
5. Start the app's stack and check that you can sign in and save something.

On a new host, set up PostgreSQL first ([setup.md](setup.md#5-the-shared-postgresql)). `provision` creates the roles and empty databases, so restore under another name and swap as above. `globals.sql` in the backup lists the old roles for reference.
