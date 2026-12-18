# Set up Portainer for csk-hub

Do this once per environment. After that, a deployment is a PR in this repository
([deployment.md](deployment.md)). Field names below follow Portainer 2.4x. If your screen
differs, look for the closest match.

Three things are added in Portainer:

| What | Where in Portainer | Used for |
| --- | --- | --- |
| Git source for `chalmers-choir/csk-infra` | **App Delivery → Sources → Add new** ("Add a new Git Repository source") | Where the stack's Compose file comes from, and how Portainer notices new commits |
| GHCR registry | **Registries → Add registry** (under Administration/Settings), not under Sources | Pulling the private app images |
| The `csk-hub` stack | **Stacks → Add stack → Git Repository** | Running the app |

The **Add new** page under Sources, which you reached as "Add GitOps Sources", only adds Git
repositories. The registry goes under **Registries**. **App Delivery → Workflows** is a read-only
list of the stacks that deploy from Git.

## 0. Before you start

- csk-hub v0.1.0 is released and pinned in `production/csk-hub/compose.yml`. Later releases
  follow [deployment.md](deployment.md).
- You need one GitHub token, owned by a maintainer. Record who owns it and when it expires.
  - **Registry token (pull):** GitHub → Settings → Developer settings → **Tokens (classic)**,
    with only the `read:packages` scope. GHCR doesn't accept fine-grained tokens. The app images
    are private.
- csk-infra itself is public, so Portainer reads it without a token.

## 1. Add the Git source

**App Delivery → Sources → Add new**:

| Field | Value |
| --- | --- |
| Source Name | `csk-infra` |
| Repository URL | `https://github.com/chalmers-choir/csk-infra` |
| Skip TLS Verification | off |
| Authentication | off: the repository is public |
| Enable polling | on |
| Fetch interval | `5m` |

Portainer tests the connection at the bottom of the form. If it fails, check the URL. Choose
**Continue**. On the access step, pick **Administrators**, then **Create**.

**Already set up with `liamcco/csk-infra`?** Open the source under **App Delivery → Sources**,
choose **Edit**, change the Repository URL to `https://github.com/chalmers-choir/csk-infra`, turn
Authentication off, and **Save Changes**. Then use **Test Connection**. The stack keeps its
settings; check under **App Delivery → Workflows** that csk-hub syncs again. GitHub redirects the
old URL for now, but don't rely on that. Afterwards, delete the old read-only token on GitHub.

Every app stack can use this one source.

## 2. Add the GHCR registry

**Registries → Add registry**. Depending on the version, Registries sits under *Administration*
or *Settings* in the left menu.

| Field | Value |
| --- | --- |
| Provider | **GitHub** (GitHub container registry) if offered, otherwise **Custom registry** with URL `ghcr.io` |
| Name | `ghcr-liamcco` |
| Username | `liamcco` |
| Personal Access Token / Password | the `read:packages` token |
| Organisation registry | off: the images are under the user `liamcco` |

Save it. Add only one ghcr.io registry: with several, Docker can pick the wrong credentials.

## 3. Retire GUD's hand-made stack

The stack GUD created runs `ghcr.io/herr-ek/csk-hub` from an old branch. It uses the same Traefik
router name (`csk_hub`) and host as the new one. **Stop** it, but don't remove it yet, so the two
don't fight over `portal.chalmerssangkor.se`. Its database holds only test data. Once the new
stack works, remove the old stack and its `db_data` volume.

## 4. Create the stack

**Stacks → Add stack**, name `csk-hub`, build method **Git Repository**:

| Field | Value |
| --- | --- |
| Source | `csk-infra` (from step 1) |
| Repository reference | `refs/heads/main` |
| Compose path | `production/csk-hub/compose.yml` |
| Additional paths | none |
| GitOps updates | on |
| Mechanism | **Polling** |
| Fetch interval | `5m` |
| Re-pull image | off: images are pinned by digest, so a new release is a new commit |
| Force redeployment | off: Portainer redeploys only when the repository changes |
| Registry (if asked) | `ghcr-liamcco` from step 2 |

**Environment variables:** use **Load variables from .env file** with the generated, gitignored
`.secrets/csk-hub.env` from your csk-infra checkout. Then set `TRUSTED_PROXIES` to the Traefik
network's subnet, shown in Portainer under **Networks → traefik_proxy**, or on the host:

```bash
docker network inspect traefik_proxy -f '{{(index .IPAM.Config 0).Subnet}}'
```

`VAPID_PUBLIC_KEY` must equal liamcco/csk-hub's `VAPID_PUBLIC_KEY` repository variable, because
the web image has it built in. The generated file already matches. Keep a copy of the values in a
password manager.

**Deploy the stack.** Then check **Containers**: postgres and redis healthy, `migrate` exited with
code 0, api healthy, web running. If a pull fails with "denied" or "unauthorized", recheck the
registry token from step 2.

## 5. DNS

Add a CNAME record `portal.chalmerssangkor.se → portainer.chs.se`, or an A record pointing at
`129.16.159.15`. Until it resolves, add this line to `/etc/hosts` on your own machine (Linux and
macOS):

```text
129.16.159.15   portal.chalmerssangkor.se
```

To use another hostname, change `PUBLIC_HOST` in the stack's environment variables. It sets both
the Traefik rule and `BETTER_AUTH_URL`.

## 6. First admin and checks

In Portainer, open the **api** container's **Console** (`/bin/sh`), then run:

```bash
bun cli.js org bootstrap --yes
bun cli.js admin bootstrap --email you@example.org --name "Your Name" --yes
```

Then check:

- `https://portal.chalmerssangkor.se/api/auth/ok` answers `{"ok":true}`.
- The site loads, you can sign in, and refreshing a deep link works.
- **App Delivery → Workflows** lists csk-hub as healthy.

## 7. Prove GitOps works

Merge a docs-only commit here and confirm csk-hub doesn't restart: its containers' uptime keeps
counting. Then do a real deployment PR.
