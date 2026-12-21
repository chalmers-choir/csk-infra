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
  `S3_REGION` (`garage`), `S3_BUCKET`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. The region
  and bucket are fixed in the app's `compose.yml`; the keys, and the endpoint if it isn't the
  default, are stack variables. Use path-style addressing (`https://<endpoint>/<bucket>/<key>`).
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

## If uploads fail

Check these once whenever an app starts storing files. Browser uploads through Traefik and CORS
are the one path the apps' automated tests don't cover, so upload one file by hand.

- **A CORS error in the browser console:** the app's origin (`https://<PUBLIC_HOST>`, exactly,
  with no trailing slash) is missing from its entry in `STORAGE_BUCKETS`. For Chalmers Sångkör,
  rerun `scripts/generate-secrets.sh`, which sets it to `https://<PUBLIC_HOST>`; for another app, add the
  origin in the script. Then update the storage stack.
- **The app's server can't reach storage** (a 503 from its image or file service, or a build that
  fails reading images): apps use the public hostname even on the same host, so the host must be
  able to reach its own public address (hairpin NAT). Check from the host:
  `docker run --rm --network traefik_proxy curlimages/curl -sI https://s3.chalmerssangkor.se/`
  should answer with an HTTP status, not hang. If it hangs, ask GUD whether hairpin NAT can be
  enabled; otherwise point that host name at Traefik inside Docker (an `extra_hosts` entry), which
  is a change to this repository.
- **403 when uploading or reading:** the key in the app's stack doesn't match its
  `STORAGE_BUCKETS` entry.

## Give an app a bucket

`scripts/generate-secrets.sh` rebuilds `STORAGE_BUCKETS` from the app files on every run, so an
entry typed into the variable by hand is dropped the next time it runs. Add the app there instead:

1. **In the app's `base/<app>/compose.yml`:** pass `S3_ENDPOINT: ${S3_ENDPOINT:-https://s3.chalmerssangkor.se}`,
   `S3_REGION: garage`, `S3_BUCKET: <app>`, and `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` as
   required variables (`${NAME:?Set NAME}`), as `base/utantill/compose.yml` does. List the three
   variables in its `stack.env.example`.
2. The generator creates a bucket entry for every app with a database in `stacks`.
   Add a CORS origin in the generator only if browsers upload directly.
3. **Run the script** (and with `--staging`), then update the storage stack first: its `setup`
   container runs again and logs the new bucket. Then set the keys in the app's stack.

## Klokkylen receipts

Traefik caps PUT bodies under `/klokkylen/pending/` at 150,000 bytes. Keep this in sync
with the receipt limit in Klokkylen. The regular S3 route handles preflight and downloads.
After merging, plan and apply the storage stack for staging and production using
[the secrets CLI](secrets-cli.md). For shared dev follow [the dev upgrade](dev.md#receipt-uploads).
Check the setup log for the matching Klokkylen origin. From that origin test a signed PUT
and preview. A preflight from a different environment must not grant access.

## Change or remove access

For stack updates, [encrypt, commit and use Portainer plan/apply](secrets-cli.md).

- **CORS origins:** Chalmers Sångkör and Klokkylen each use their own `https://<PUBLIC_HOST>`. For other apps, add origins in
  the generator. Rerun it and update the storage stack. Setup replaces the bucket's origins.
- **Rotate a key:** setup only adds keys. Empty `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` in
  the app's `.secrets` file and rerun `scripts/generate-secrets.sh`, which generates a new key and
  rebuilds the entry. For Utantill, also delete its entry from `.secrets/storage.env`: the script
  adopts the key it finds there. Update the storage stack and then the app, and delete the old key.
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
