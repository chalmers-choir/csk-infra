# File storage

The stack `storage` runs [Garage](https://garagehq.deuxfleurs.fr/), which stores the apps' files and speaks the
same protocol as Amazon S3. Each environment has its own.

- Each app has **one bucket**, named after the app, and one key that opens only that bucket.
- **Files are private.** The app checks who is asking, then sends the file or a short-lived link to it.
- **Browsers upload straight to the storage**, with a short-lived link from the app. The bucket accepts this only
  from the app's own address.
- An upload can be at most **100 MB** per request. Larger ones get the answer 413. The apps set their own limits
  below that.

The apps use `https://s3.chalmerssangkor.se` even though they run on the same server, because the links are
signed for that name.

## How buckets are created

The variable `STORAGE_BUCKETS` in the `storage` stack lists every bucket, its key and its allowed address.
`scripts/secrets/generate-secrets.sh` builds it from the apps' files, so never edit it by hand. Each time the stack is
deployed, the `setup` container creates what is missing and updates the allowed addresses. It never removes
anything.

- A new app: [Add a new app](add-an-application.md).
- A new address for an app: change its `PUBLIC_HOST`, run the script, and
  [send](environment.md#change-a-value) `storage` as well as the app.

## If `setup` fails

Its log names the entry or the call that failed. A malformed entry fails before anything changes, and `setup` is
safe to run again.

If the address shows Traefik's 404 page or has no certificate, its DNS record doesn't point to the server yet, or
the `garage` container isn't running.

## If uploads fail

| What you see | Cause and solution |
| --- | --- |
| A CORS error in the browser's console | The app's address isn't the one the bucket allows. Check the app's `PUBLIC_HOST`, run the script and send `storage` |
| 403 | The app's key isn't the one in `STORAGE_BUCKETS`. Send `storage`, then the app |
| 413 | The file is larger than 100 MB |
| The app says that storage is unavailable | The server may not reach its own public address. Test it as below |

```bash
docker run --rm --network traefik_proxy curlimages/curl -sI https://s3.chalmerssangkor.se/
```

Run it on the server. Any HTTP status means that it works. If it hangs, ask GUD whether the server can reach its
own public address ("hairpin NAT").

Automatic tests don't cover uploads from a real browser, so try one after changing storage or an app's address.

## Garage's own commands

The container has no shell. In Portainer, open the `garage` container's **Console**, choose **Custom command** and
enter one of these. On the server, put `docker exec <garage container>` in front.

```text
/garage status
/garage bucket list
/garage key list
```

### Replace a key

[Rotate it](environment.md#rotate-a-generated-secret) as usual, then remove the old key, which keeps working until
you do:

```text
/garage key delete --yes <old key id>
```

### Delete a bucket

Do this only for an app that is gone, and after a backup. Garage refuses while the bucket has files.

```text
/garage bucket delete --yes <bucket>
```

## Backups

**There are no automatic backups**, and Garage keeps a single copy of each file.
[Issue 70](https://github.com/chalmers-choir/csk-infra/issues/70) tracks this. To make one by hand, stop the
container and copy the volumes `storage_garage_meta` and `storage_garage_data` **together**. One is useless
without the other.
