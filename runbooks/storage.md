# Object storage

The `storage` stack runs [Garage](https://garagehq.deuxfleurs.fr/), an S3-compatible server, for
every app that stores files. Why and how apps use it: [ADR 1](../docs/adr/0001-object-storage.md).

## First setup

1. **Variables.** Fill in [stack.env.example](../production/storage/stack.env.example). The
   generated, gitignored `.secrets/storage.env` already has the secrets and a key per app.
2. **Stack.** As in [portainer-setup.md](portainer-setup.md) step 4: name `storage`, Compose path
   `production/storage/compose.yml`.
3. **DNS.** A CNAME `s3.chalmerssangkor.se → portainer.chs.se`, like the other apps.
4. **Check.** The `setup` container exits with code 0. Its log ends with
   `Storage ready: <buckets>`. The first deploy also logs `Layout applied`.
   `https://s3.chalmerssangkor.se/` answers with an XML error from Garage, not Traefik's 404 page.

## Give an app a bucket

1. Generate a key: `echo "GK$(openssl rand -hex 12),$(openssl rand -hex 32)"`.
2. Add `<app>,<key id>,<secret>` to the storage stack's `STORAGE_BUCKETS` (entries are separated
   by spaces). If the app's browsers upload directly, append its origins, such as
   `,https://chalmerssangkor.se`.
3. **Update the stack** in Portainer. The `setup` container runs again and logs the new bucket.
4. In the app's stack set `S3_ENDPOINT=https://s3.chalmerssangkor.se`, `S3_REGION=garage`,
   `S3_BUCKET=<app>`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`.

## Change or remove access

- **CORS origins:** edit the entry and update the stack. Setup replaces the bucket's origins.
- **Rotate a key:** setup only adds keys. Replace the entry's key with a new one, update the
  storage stack and then the app, and delete the old key.
- **Removing an entry** from `STORAGE_BUCKETS` deletes nothing. Delete a bucket deliberately, and
  only after backing it up; Garage refuses to delete a bucket that still has objects.

The Garage image has no shell, but its CLI runs as a one-off command. In Portainer, open the
garage container's **Console**, choose *Command: custom*, and enter the command; on the host,
use `docker exec <garage container> /garage …`:

```text
/garage key list
/garage key delete --yes <old key id>
/garage bucket list
/garage bucket delete --yes <bucket>
```

## Backups

Back up the `storage_garage_meta` and `storage_garage_data` volumes **together**, with the
container stopped or from a snapshot, so metadata and data match. Each object is stored once, so
the backup is the only other copy. Automating this is part of liamcco/csk-hub#16.
