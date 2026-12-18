# Deploy or roll back a release

## Deploy

1. Find the app's release on GitHub. The draft or published release lists each image as
   `ghcr.io/liamcco/<image>:<version>@sha256:<digest>`.
2. Read its changelog section for migrations, new environment variables and breaking changes.
   Add any new variables to the Portainer stack **before** merging.
3. Open a PR here that changes only that stack's image references, for example in
   `production/csk-hub/compose.yml`:

   ```yaml
   x-api-image: &api-image ghcr.io/liamcco/csk-hub-api:0.2.0@sha256:…
   x-web-image: &web-image ghcr.io/liamcco/csk-hub-web:0.2.0@sha256:…
   ```

   Use the same release for every image of the stack. Put the release link, migrations and the
   checks you'll do in the PR description.
4. Merge at a quiet time, not during a concert or ticket sale. Portainer picks up the change at
   its next poll (five minutes). To deploy at once, open the stack in Portainer and choose
   **Pull and redeploy**.
5. Check the result: the stack's containers are running, `migrate` exited 0, the site loads, you
   can sign in, and one real workflow works. If something is wrong, roll back.

## Roll back

Revert the deployment PR and merge the revert; Portainer redeploys the previous images.

A revert does not undo database migrations. If the new release changed the schema in a way the
old version can't read, don't revert: fix forward, or restore a backup only after deciding what
data written since then you can lose. Pause the stack's GitOps updates in Portainer while you
decide.

## Emergency changes in Portainer

If you change a stack in Portainer's editor, copy the change into a PR here straight away.
Otherwise the next poll overwrites it.
