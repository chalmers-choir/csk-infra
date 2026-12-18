# Object storage

The `storage` stack runs [Garage](https://garagehq.deuxfleurs.fr/), an S3-compatible server, for
every app that stores files. Why and how apps use it: [ADR 1](../docs/adr/0001-object-storage.md).

## First setup

1. **Variables.** Fill in [stack.env.example](../infrastructure/storage/stack.env.example). The
   `.secrets/storage.env` from `scripts/generate-secrets.sh` already has the secrets and a key per
   app, matching the apps' own files.
2. **Stack.** As in [portainer-setup.md](portainer-setup.md) step 4: name `storage`, Compose path
   `infrastructure/storage/compose.yml`.
3. **DNS.** A CNAME `s3.chalmerssangkor.se → portainer.chs.se`, like the other apps.
4. **Check.** The `setup` container exits with code 0. Its log ends with
   `Storage ready: <buckets>`. The first deploy also logs `Layout applied`.
   `https://s3.chalmerssangkor.se/` answers with an XML error from Garage, not Traefik's 404 page.

Do this before deploying any app that stores files: today that's Chalmers Sångkör from the
release after v0.0.2. `.secrets/storage.env` also declares a bucket for Utantill, which keeps its
files on its own volume until it moves to S3; the bucket just stays empty until then.

### If the check fails

- **`setup` exits with an error:** its log names the entry or API call. A malformed
  `STORAGE_BUCKETS` entry (key id `GK` + 24 hex digits, secret 64 hex digits, origins without a
  path) fails before anything changes. Fix the variable and update the stack; setup is safe to
  run again.
- **Traefik's 404, or no certificate:** DNS for `S3_HOST` doesn't point at the host yet, or the
  garage container isn't on `traefik_proxy`.

## Connect Chalmers Sångkör

In this order:

1. The `storage` stack is running and its check passes (above).
2. Release Sångkör (the first release after v0.0.2 stores media in S3) and publish it. Its
   deployment PR here pins the new image.
3. Before merging that PR, set `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` in the
   chalmers-sangkor stack, from `.secrets/chalmers-sangkor.env`. Endpoint, region and bucket are
   already in its compose file. Remove `BLOB_READ_WRITE_TOKEN` from the compose file in the same
   PR.
4. Merge. The container builds the site (a few minutes), reading every published image from
   storage: a fresh database has none, so this can't fail on images yet.
5. In the site's admin, upload one image. It must reach **ready**. That proves the browser's
   upload through Traefik and CORS, the one path the automated tests don't cover.

If the upload fails:

- **In the browser console, a CORS error:** the site's origin (`https://<PUBLIC_HOST>`, exactly,
  with no trailing slash) is missing from the `chalmers-sangkor` entry in `STORAGE_BUCKETS`.
  Add it and update the storage stack.
- **"Bildtjänsten kunde inte slutföra åtgärden" (503), or the build fails reading images:** the
  site's server can't reach storage. Apps use the public hostname even on the same host, so the
  host must be able to reach its own public address (hairpin NAT). Check from the host:
  `docker run --rm --network traefik_proxy curlimages/curl -sI https://s3.chalmerssangkor.se/`
  should answer with an HTTP status, not hang. If it hangs, ask GUD whether hairpin NAT can be
  enabled; otherwise point that host name at Traefik inside Docker (an `extra_hosts` entry), which
  is a change to this repository.
- **403 when uploading:** the key in the site's stack doesn't match its `STORAGE_BUCKETS` entry.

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
