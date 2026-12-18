# Object storage

The `storage` stack runs [Garage](https://garagehq.deuxfleurs.fr/), an S3-compatible server, for
every app that stores files. Why, and how apps use it: the [README](../README.md#how-its-set-up).
First-time setup: [setup.md](setup.md#6-the-object-storage).

## How apps use it

Every app that stores files follows the same convention:

- **One bucket per app**, named after the app, and **one access key per app** that can read and
  write only that bucket. The key can't change the bucket's settings.
- **Buckets are declared**, not clicked: each is an entry in the stack's `STORAGE_BUCKETS`, and the
  `setup` job creates whatever is missing on every deploy. It never deletes anything.
- **The same five variables in every app:** `S3_ENDPOINT` (`https://s3.chalmerssangkor.se`),
  `S3_REGION` (`garage`), `S3_BUCKET`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. Use
  path-style addressing (`https://<endpoint>/<bucket>/<key>`).
- **Objects are private.** The app checks access, then streams the object or redirects to a
  short-lived presigned download URL.
- **Browsers upload with presigned PUT URLs.** The app checks the user and the file, signs a URL
  for one object, and the browser uploads to it. The bucket allows only the app's own origins
  (CORS, set from `STORAGE_BUCKETS`).
- **Use the standard client**, not a package of ours: `@aws-sdk/client-s3` with
  `@aws-sdk/s3-request-presigner` on Node, or the `S3Client` built into Bun.
- **Apps reach storage through its public hostname**, even from the same host, because presigned
  URLs are signed for that hostname.
- **Development uses the same server:** an app's development Compose runs Garage locally.

## If `setup` fails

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
   already in its compose file, which no longer passes `BLOB_READ_WRITE_TOKEN`: delete it from
   the stack.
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

## Connect Utantill

Utantill keeps uploaded source archives (`sources/<sha256>.zip`) in its bucket; its server reads and
writes them, so the entry has no CORS origins. Releases before the S3 move kept them on the
stack's `blobs` volume. In this order:

1. **Check for existing files** before deploying the S3 release: open the current utantill `app`
   container's **Console** and run `ls -la /app/.data/blobs/sources`. If it's missing or empty,
   there is nothing to copy; skip step 4.
2. The `utantill` entry is in the storage stack's `STORAGE_BUCKETS` (`scripts/generate-secrets.sh`
   adds it), and the storage stack has been updated since. Set `S3_ACCESS_KEY_ID` and
   `S3_SECRET_ACCESS_KEY` in the utantill stack to that entry's key id and secret.
3. Merge the deployment PR that pins the S3 release. It also runs migrations with
   `bun run db:migrate`: the image runs on Bun and has no `npm`.
4. **Only if step 1 found files:** copy them into the bucket under the same keys before anyone
   uploads again, for example from a one-off container that mounts the old volume (Portainer
   names it `utantill_blobs`):
   `docker run --rm -v utantill_blobs:/data:ro -e AWS_ACCESS_KEY_ID=<key id> -e AWS_SECRET_ACCESS_KEY=<secret> amazon/aws-cli s3 cp --recursive /data/sources s3://utantill/sources --endpoint-url https://s3.chalmerssangkor.se --region garage`.
   That needs host access; ask GUD if Portainer won't create the container. Removing the volume
   from the compose file leaves the volume itself on the host, so the files wait until copied.
5. As an editor, open a song's source archive download. It comes from the bucket now.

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
the backup is the only other copy. Automating this comes with the database backups
([postgres.md](postgres.md#backups-next-step)).
