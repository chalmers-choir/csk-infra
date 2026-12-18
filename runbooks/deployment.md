# Deploy or roll back a release

## Deploy

Publishing an app's GitHub Release opens the deployment PR automatically: the app's "Propose
deployment" workflow starts this repository's
[propose-deployment.yml](../.github/workflows/propose-deployment.yml). That workflow checks the
image references, pins them in the app's compose file and opens a PR titled
`Deploy <app> <version>`. It flags whether the release adds migrations. Review it as in steps
2–5 below. To propose by hand, run **Actions → Propose deployment → Run workflow**, or follow
steps 1–3.

An app without a compose file under `production/` gets no PR. Add its stack first.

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

## The registry token

Portainer pulls the app images with a classic token that has only `read:packages`, stored in the
`ghcr-liamcco` registry ([ADR 2](../docs/adr/0002-portainer-registry-login.md)). When it expires,
running stacks keep running, but the next deployment of an app with a private image fails with
"unauthorized" or "denied".

1. Its owner generates a new one: GitHub → Settings → Developer settings → **Tokens (classic)**,
   only `read:packages`, with an expiry.
2. In Portainer, **Registries → ghcr-liamcco → Edit**, paste the new token and save.
3. Redeploy one stack with a private image (**Pull and redeploy**) to check it, then revoke the
   old token on GitHub.
4. Record the new expiry date.

If the owner leaves, another maintainer whose account can read the packages makes a token and
changes the registry's username as well. Once the images live under `chalmers-choir`, a machine
account in the organisation should own it instead.

## The token that lets apps propose deployments

Each app repository has a secret `CSK_INFRA_TOKEN`: a fine-grained token with access to
`csk-infra` only, and only **Actions: Read and write**. It can start this repository's workflows.
It can't push code or merge PRs. The workflow itself opens the PR with csk-infra's own
`GITHUB_TOKEN`.

1. GitHub → Settings → Developer settings → **Fine-grained tokens** → *Generate new token*.
   Name it `csk-infra propose deployments` and pick an expiry. **Resource owner:**
   `chalmers-choir`. Repository access: *Only select repositories* → `csk-infra`. Permissions:
   *Actions: Read and write*. If the organisation requires approval for fine-grained tokens, an
   owner approves it under the organisation's **Settings → Personal access tokens → Pending
   requests**.
2. Store it in each app repository. Every command prompts for the value:

   ```bash
   for repo in csk-hub utantill csk-bookie klokkylen chalmers-sangkor; do
     gh secret set CSK_INFRA_TOKEN -R liamcco/$repo
   done
   ```

   When an app moves to `chalmers-choir`, set the secret on its new repository, or make it an
   organisation secret shared with the app repositories.
3. Note the owner and expiry date. When it expires, generate a new one and run step 2 again.
   Without the secret, a published release logs "CSK_INFRA_TOKEN is not set". With an expired or
   unapproved one, the app's Propose deployment run fails. Either way, propose by hand.

Each app finds this repository through its variable `CSK_INFRA_REPO`
(`chalmers-choir/csk-infra`), and falls back to `liamcco/csk-infra`. Apps already in
`chalmers-choir` can drop the variable once their workflow's default is updated.

In this repository, **Settings → Actions → General → Workflow permissions** must allow GitHub
Actions to create pull requests. The organisation's own Actions settings can block this, so an
organisation owner may need to allow it there first.
