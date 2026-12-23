# Set up production

Everything needed to build production from nothing, in order. Do the steps top to bottom: each
one assumes the ones before it. Field names follow Portainer 2.4x; if your screen differs, look
for the closest match. After setup, every change is a PR ([releases.md](releases.md)).

**Replacing an older setup** (such as the stacks that ran their own PostgreSQL, or GUD's
hand-made csk-hub stack): remove those stacks and their volumes in Portainer first, then follow this page. Nothing in them is worth keeping yet. Once real data
exists, plan a migration instead.

## 1. What others provide

Ask for these first. Nothing below works without them.

| What | From | Needed for |
| --- | --- | --- |
| A Portainer account with administrator access | GUD, who runs the Docker host | every step in Portainer |
| Traefik on the host: external network `traefik_proxy`, entrypoint `websecure`, certificate resolver `letsencrypt` | GUD | HTTPS for every site; the names appear in each Compose file's labels. If they differ, change them in every Compose file first. |
| The host's address: `portainer.chs.se`, `129.16.159.15` | GUD | DNS records |
| DNS for `chalmerssangkor.se`, one record per hostname | whoever administers the domain | each stack's `PUBLIC_HOST`, and `s3.chalmerssangkor.se` |
| Write access to this repository, and admin on each app repository | an owner of `chalmers-choir` and of the app repositories | merging deployments, setting secrets |

## 2. Credentials

1. **Recover existing files first** with [SOPS](secrets-cli.md). For a brand new installation
   only, configure recipients and generate the initial variables.

   ```bash
   scripts/generate-secrets.sh
   ```

   It writes `.secrets/<stack>.env` for every stack, with every random value generated and the
   shared ones matching ([scripts/README.md](../scripts/README.md)).
   Fill in required values locally, then encrypt, review, commit and push.

2. **Create the GitHub tokens and settings** listed under *GitHub* in
   [credentials.md](credentials.md). Run `scripts/wizard-infra-token.sh` to set `CSK_INFRA_TOKEN`
   in each app repository. Separately, grant permission for
   this repository's Actions to open PRs.
3. Record each credential’s owner and expiry date privately.

## 3. Portainer: Git source

**App Delivery → Sources → Add new** ("Add a new Git Repository source"). Sources only adds Git
repositories. No registry is needed: every image is public.

| Field | Value |
| --- | --- |
| Source Name | `csk-infra` |
| Repository URL | `https://github.com/chalmers-choir/csk-infra` |
| Skip TLS Verification | off |
| Authentication | off: the repository is public |
| Enable polling | on |
| Fetch interval | `5m` |

Portainer tests the connection at the bottom of the form. Choose **Continue**, pick
**Administrators** on the access step, then **Create**. Every stack uses this one source.

## 4. How to create a stack

Before the first app deploy, run [`scripts/wizard-ghcr.sh`](../scripts/README.md#wizard-ghcrsh)
to verify anonymous access to the pinned images. After merging stack configuration and encrypted
secrets, fetch main and run [`scripts/wizard-portainer-stack.sh`](../scripts/README.md#wizard-portainer-stacksh).
Choose the environment, stack and endpoint, then confirm creation. Follow the DNS instructions
and run the offered app check once DNS and TLS are ready. Keep the production website on its
current host until its content and media have been imported and checked.

For manual creation, use **Stacks → Add stack**, build method **Git
Repository**:

| Field | Value |
| --- | --- |
| Name | the stack's folder name, such as `postgres` or `csk-hub` |
| Source | `csk-infra` |
| Repository reference | `refs/heads/main` |
| Compose path | the folder's `compose.yml`: `infrastructure/<stack>/compose.yml`, or for an app `base/<app>/compose.yml` |
| Additional paths | none for `infrastructure/`; for an app, its production pins file `production/<app>/compose.yml` |
| GitOps updates | on, mechanism **Polling**, fetch interval `5m` |
| Re-pull image | off: images are pinned by digest, so a new release is a new commit |
| Force redeployment | off: Portainer redeploys only when the repository changes |

**Initial creation only.** Load variables from the verified local dotenv file corresponding
to the committed ciphertext and deploy the stack. For existing stacks use
[Portainer plan/apply](secrets-cli.md) after each encrypted change, including wizard updates.

If a pull fails, rerun `scripts/wizard-ghcr.sh`. Check the pin and package permissions before
changing visibility. GitHub makes publication permanent.

## 5. The shared PostgreSQL

1. **Volume and network**, once per host. In Portainer, **Volumes → Add volume**: name
   `csk-postgres-data`, driver `local`. **Networks → Add network**: name `csk-database`, driver
   `bridge`, **Isolated network** on. Or on the host:

   ```bash
   docker volume create csk-postgres-data
   docker network create --internal csk-database
   ```

   The stack only references them, so removing or redeploying it can't delete the data.
2. **The `postgres` stack**, as in step 4, Compose path `infrastructure/postgres/compose.yml`.
3. **Check:** `postgres` is healthy, and `provision` exits with code 0 with a log ending in
   `Provisioned: csk_hub csk_bookie …`, one name per app. If it fails, see
   [postgres.md](postgres.md#if-provision-fails).

## 6. The object storage

1. **The `storage` stack**, as in step 4, Compose path `infrastructure/storage/compose.yml`.
2. **DNS:** a CNAME `s3.chalmerssangkor.se → portainer.chs.se`.
3. **Check:** `setup` exits with code 0 and logs `Storage ready: <buckets>` (the first deploy also
   logs `Layout applied`). `https://s3.chalmerssangkor.se/` answers with an XML error from
   Garage, not Traefik's 404 page. If not, see [storage.md](storage.md#if-setup-fails).

The [`observability` stack](observability.md#set-it-up) can be added now or later. No app needs it to run.

## 7. CSK Hub

The other apps sign in through Hub, so it comes first.

1. **The `csk-hub` stack**, as in step 4, Compose path `base/csk-hub/compose.yml` and additional
   path `production/csk-hub/compose.yml`. Before deploying, set `TRUSTED_PROXIES` to the Traefik
   network's subnet, shown under **Networks → traefik_proxy**, or on the host:

   ```bash
   docker network inspect traefik_proxy -f '{{(index .IPAM.Config 0).Subnet}}'
   ```

2. **Check:** `migrate` exits with code 0, redis and api are healthy, web is running. If
   `migrate` logs `csk-postgres did not answer`, the `postgres` stack isn't running or the
   `csk-database` network is missing.
3. **DNS:** a CNAME `portal.chalmerssangkor.se → portainer.chs.se`, or an A record for
   `129.16.159.15`. Until it resolves, add `129.16.159.15 portal.chalmerssangkor.se` to
   `/etc/hosts` on your own machine.
4. **First organisation and admin.** In Portainer, open the **api** container's **Console**
   (`/bin/sh`):

   ```bash
   bun cli.js org bootstrap --yes
   bun cli.js admin bootstrap --email you@example.org --name "Your Name" --yes
   ```

5. **Check:** `https://portal.chalmerssangkor.se/api/health` answers `{"status":"ok",…}`, you can sign
   in, and refreshing a deep link works.
6. **Prove GitOps works:** merge a docs-only commit here and check that csk-hub doesn't restart
   (its containers' uptime keeps counting).

Hub sends no email until SMTP is set: with `EMAIL_MODE=log` it writes invites to its log. Set
`EMAIL_MODE=smtp` and the `SMTP_*` variables before inviting anyone ([credentials.md](credentials.md#outside-accounts)).

## 8. The other apps

Create each as in step 4, add its DNS record as in step 7, and then its Hub sign-in client: in
Hub, **Admin → OIDC clients**, a client with the callback `https://<host><callback>`.
`scripts/wizard-hub-clients.sh` walks you through all four and writes the values to `.secrets/`
([scripts/README.md](../scripts/README.md#wizard-hub-clientssh)). For Bookie and Klokkylen,
set `TRUSTED_PROXIES` on both staging and production to the same Traefik subnet as Hub
before deploying. Leave the Hub client credentials empty until the client exists. Once the client exists, set all three in the app's stack (the issuer is
`https://portal.chalmerssangkor.se/api/auth`) and update it.

| Stack | Compose path (additional path: `production/<app>/compose.yml`) | Host | Hub client callback |
| --- | --- | --- | --- |
| `utantill` | `base/utantill/compose.yml` | `utantill.chalmerssangkor.se` | `/api/auth/callback` and Utantill access control |
| `klokkylen` | `base/klokkylen/compose.yml` | `klokkylen.chalmerssangkor.se` | `/api/auth/callback`, Basic profile and Klokkylen access control |
| `csk-bookie` | `base/csk-bookie/compose.yml` | `bookie.chalmerssangkor.se` | `/api/staff/hub/callback`, Basic profile, Bookie access control and the API resource Refresh the choir website |
| `chalmers-sangkor` | `base/chalmers-sangkor/compose.yml` | `chalmerssangkor.se` | `/api/admin/oidc/callback/` (with the slash), Basic profile and Website access control |

**Check** each: `migrate` exits with code 0, then the app starts.

- **Chalmers Sångkör** starts within seconds, since its image already holds the built site. On a
  fresh database the site is empty until content is imported. It stores media in its bucket: upload one image in the site's admin to check it ([storage.md](storage.md#if-uploads-fail)).
- **Bookie** needs Mollie keys and SMTP before it sells tickets
  ([credentials.md](credentials.md#outside-accounts)). Leave every `SMTP_*` empty until the mail
  server is ready: until `SMTP_SERVER`, `SMTP_PORT` and both `TICKET_*` values are set, ticket mail
  stays off and deliveries wait in a queue.

## 9. Adding a new app later

1. In the app's repository: a release workflow that publishes its images, and a migrate step in
   its image ([releases.md](releases.md)).
2. Here, in one PR: `base/<app>/compose.yml` and `stack.env.example`, plus the pins files
   `production/<app>/compose.yml` and `staging/<app>/compose.yml`, following an existing app
   ([staging.md](staging.md#how-a-stack-is-split)). Give it a Traefik router name no other stack uses and its own
   `PUBLIC_HOST`. Add it to the app list and image list in
   `.github/workflows/propose-deployment.yml`, and to the stack list in
   `scripts/generate-secrets.sh`. Update the image mapping in `scripts/pin-release.sh`,
   both hostnames in `scripts/check-deployment.sh` and the repository list in
   `scripts/wizard-infra-token.sh`. Verify the new pins with `scripts/wizard-ghcr.sh`.
3. Its database: a line in the stack list of `scripts/generate-secrets.sh`, which adds it to
   `DATABASES` ([postgres.md](postgres.md#give-an-app-a-database)). If it stores files, a bucket
   ([storage.md](storage.md#give-an-app-a-bucket)).
4. Then step 8 for the stack itself.
