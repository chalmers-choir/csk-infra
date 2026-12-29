# File storage

The stack `storage` runs [Garage](https://garagehq.deuxfleurs.fr/), which stores the apps' files and speaks the
same protocol as Amazon S3. Each environment has its own.

- Each app has **one bucket**, named after the app, and one key that opens only that bucket.
- Follow the [application storage contract](https://github.com/chalmers-choir/.github/blob/main/docs/storage.md).
  Use the application API even for public files. Keep the public HTTPS S3 routers for the application servers; browser CORS is disabled.
- The S3 router limits each request to 100 MB. Check application routers and framework limits
  separately. Multipart requests can make a larger object.
- Use path-style requests to `S3_ENDPOINT` (HTTPS on the environment's S3 host), `S3_REGION=garage`,
  `S3_BUCKET` equal to the app name and a unique `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`.
  Generate with the other environments present to catch reused credentials. Before rollout compare
  each rendered binding with the intended Garage key and bucket grants. Verify read/write only,
  no owner or unrelated grants. Setup is additive. Revoke stale permissions explicitly.

## Disposable tests

Put Garage 2.6.0 on PATH. From this checkout run
`python3 scripts/garage-test.py bun run test:storage` with the consumer test command in place
of the example. The wrapper starts a temporary loopback node, supplies the five settings and a
second bucket and key under `OTHER_S3_` on the same endpoint, and removes the node on exit.
Never load deployed dotenv files. Exercise both grants and denied reads and writes across them.

## Rollout checks

Compare the effective dev stack with main ([dev drift](https://github.com/chalmers-choir/csk-infra/issues/283)).
In each environment check DNS, TLS and a signed list of at most one object from inside the app.
This exercises public routing back to Garage. Confirm a foreign key is denied. Check Garage status,
free space on both volumes and failed or aging cleanup jobs. Alert on unhealthy nodes, projected
disk exhaustion or retries exceeding the retention budget. Use read-only `feature.checked` probes.
Keep storage out of database health. Verify a replacement key before revoking the old one below.

## How buckets are created

The variable `STORAGE_BUCKETS` in the `storage` stack lists every bucket and its key.
`scripts/secrets/generate-secrets.py` builds it from the apps' files, so never edit it by hand. Each time the stack is
deployed, the `setup` container creates what is missing and removes obsolete CORS rules. It does not delete buckets, application keys or objects. Legacy trailing origins in existing encrypted/Portainer values are ignored; regenerate settings at the next routine sync.

- A new app: [Add a new app](add-an-application.md).
- A new address for an app: change its `PUBLIC_HOST` and [send](environment.md#change-a-value) the app settings; storage does not depend on the browser hostname.

## If `setup` fails

Its log names the entry or the call that failed. A malformed entry fails before anything changes, and `setup` is
safe to run again.

If the address shows Traefik's 404 page or has no certificate, its DNS record doesn't point to the server yet, or
the `garage` container isn't running.

## If uploads fail

| What you see | Cause and solution |
| --- | --- |
| A CORS error in the browser's console | The browser should call its own application API, never Garage directly. Check the deployed application version. |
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


Before migrating Bookie real production data, record a successful paired recovery in #70. Pause writers, cleanup
and background jobs, drain in-flight changes, record the cutoff and take matching PostgreSQL
snapshots and both stopped Garage volumes. Encrypt and copy off-host with the configuration
and separately protected credential recovery material. Verify checksums before resuming.
Record the measured recovery point, restore time and approved loss window. Keep object versions
through the longest restorable database window, including point-in-time recovery and backup lag.

Restore the pair onto an isolated network with outbound jobs disabled. Check grants, compare
every live reference with object size and byte digest, inventory orphans and investigate missing
bytes before reopening writes. Rehearse reverting to the previous matched pair and replaying
verified writes forward. Never roll back one store alone. Keep the source intact until sign-off.
