# 1. Apps store files in one S3-compatible service, one bucket per app

**Status:** Accepted · 2026-12-18

## Context

Chalmers Sångkör keeps media in Vercel Blob, and Utantill can store uploaded sources there or on
disk. Now that the apps run on our own Docker host, most of them will need durable file storage
sooner or later. Nothing is in production yet, so there is nothing to migrate.

The options we weighed:

- **A volume per app, files on disk.** Simplest for one app. Every app needs its own upload route
  (browsers can't write to a volume), and storage code differs from app to app.
- **One shared volume.** Every app could read and delete every other app's files.
- **Our own storage package.** About 50 lines of code that would need publishing to a private
  registry, a token in every CI run and image build, and a release whenever it changes. The parts
  that differ per app (access rules, size limits, image processing) wouldn't belong in it.
- **One S3-compatible service.** One more service to run. In exchange, every runtime already has
  a maintained client, and browsers can upload directly with presigned URLs, as they did with
  Vercel Blob.

## Decision

Run one [Garage](https://garagehq.deuxfleurs.fr/) node as the `storage` stack
(`infrastructure/storage/`), published by Traefik as `https://s3.chalmerssangkor.se`. Every app that
stores files follows the same convention:

- **One bucket per app**, named after the app, and **one access key per app** that can read and
  write only that bucket. The key can't change the bucket's settings.
- **Buckets are declared**, not clicked: each is an entry in the stack's `STORAGE_BUCKETS`, and a
  setup job creates whatever is missing on every deploy. It never deletes anything.
- **The same five variables in every app:** `S3_ENDPOINT` (`https://s3.chalmerssangkor.se`),
  `S3_REGION` (`garage`), `S3_BUCKET`, `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`. Use
  path-style addressing (`https://<endpoint>/<bucket>/<key>`).
- **Objects are private.** The app checks access, then streams the object or redirects to a
  short-lived presigned download URL.
- **Browsers upload with presigned PUT URLs.** The app checks the user and the file, signs a URL
  for one object, and the browser uploads to it. The bucket allows only the app's own origins
  (CORS, set from `STORAGE_BUCKETS`).
- **Use the standard client**, not a package of ours: `@aws-sdk/client-s3` with
  `@aws-sdk/s3-request-presigner` on Node, or the `S3Client` built into Bun. Each app keeps a
  small storage module of its own. Extract a shared package only if three apps copy it and the
  copies drift.
- **Development uses the same server:** an app's `compose.dev.yaml` runs Garage locally, so code
  runs against the same API in development and production.

## Consequences

- One more stack to run and update. Garage is a single binary with modest needs.
- Garage stores each object once (`replication_factor = 1`). **Backups are the only second copy**:
  the `garage_meta` and `garage_data` volumes, copied together, as part of the backups planned in
  liamcco/csk-hub#16. Until then, files that can't be recreated aren't safe.
- Apps reach the storage through its public hostname, including from the same host. Presigned
  URLs are signed for that hostname, so server and browser must use the same endpoint.
- Moving to another S3 service later (a second Garage node, or a hosted provider) changes only
  the five variables, not app code.
- Utantill's disk storage and Sångkör's Vercel Blob storage move to S3 one app at a time.
