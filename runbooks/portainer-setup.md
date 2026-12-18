# Set up Portainer for csk-hub

Once per environment. Afterwards, deployments are PRs in this repository
([deployment.md](deployment.md)).

The stack is a **Git-backed Stack**. Portainer's **App Delivery** section isn't where you create
it: **Sources** stores the Git and registry credentials, and **Workflows** is a read-only list of
the GitOps stacks, showing whether each is healthy or syncing. You create the stack under
**Stacks**.

## 0. Before you start

- The first csk-hub release exists. In liamcco/csk-hub, add a `## v0.1.0 — <date>` section to
  `CHANGELOG.md`, merge it, then `git tag -a v0.1.0 -m "CSK Hub v0.1.0" origin/master && git push
  origin v0.1.0`. Wait for the Release workflow, publish the draft release, and copy the two
  digests into `production/csk-hub/compose.yml` (see deployment.md).
- Two GitHub tokens, owned by a maintainer. Note who owns them and when they expire:
  - **Git (read-only):** a fine-grained token with access to `liamcco/csk-infra` only, with
    *Contents: Read-only*.
  - **Registry (pull):** a classic token with only `read:packages`. GHCR doesn't accept
    fine-grained tokens. The app images are private, like most of the app repositories.

## 1. Sources

In **App Delivery → Sources**, or **Registries** and **Settings → Credentials** in older
versions, add:

1. **Registry:** type *Custom registry* (or *GitHub*), URL `ghcr.io`, username `liamcco`,
   password the `read:packages` token. Use **Test connection**.
2. **Git credential:** username `liamcco`, password the read-only Git token.

## 2. Retire GUD's hand-made stack

The stack GUD created runs `ghcr.io/herr-ek/csk-hub` from an old branch and uses the same Traefik
router name (`csk_hub`) and host. **Stop** it (don't remove it yet) so the two don't fight over
`portal.chalmerssangkor.se`. Its database holds only test data. Remove the stack and its
`db_data` volume once the new stack works.

## 3. Create the stack

**Stacks → Add stack**:

| Field | Value |
| --- | --- |
| Name | `csk-hub` |
| Build method | Repository |
| Repository URL | `https://github.com/liamcco/csk-infra` |
| Repository reference | `refs/heads/main` |
| Compose path | `production/csk-hub/compose.yml` |
| Authentication | on, with the Git credential from step 1 |
| GitOps updates | on, mechanism **Polling**, interval `5m` |
| Re-pull image | off: images are pinned by digest, so a new digest is a new commit |
| Force redeployment | off |

**Environment variables:** use *Load variables from .env file* with your local
`.secrets/csk-hub.env`, which is generated and gitignored. Otherwise enter the keys from
`stack.env.example`. Set `TRUSTED_PROXIES` to the Traefik network's subnet. On the host, or in
Portainer under **Networks → traefik_proxy**:

```bash
docker network inspect traefik_proxy -f '{{(index .IPAM.Config 0).Subnet}}'
```

`VAPID_PUBLIC_KEY` must equal liamcco/csk-hub's `VAPID_PUBLIC_KEY` repository variable, because
the web image has it built in. Keep a copy of the values in a password manager.

**Deploy the stack.** Expect: postgres and redis healthy, `migrate` exited with code 0, api
healthy, web running.

## 4. DNS

Add a CNAME record `portal.chalmerssangkor.se → portainer.chs.se`, or an A record pointing at
`129.16.159.15`. Until it resolves, add this line to `/etc/hosts` on your own machine (Linux and
macOS):

```text
129.16.159.15   portal.chalmerssangkor.se
```

To use another hostname, change `PUBLIC_HOST` in the stack's variables. It sets both the Traefik
rule and `BETTER_AUTH_URL`.

## 5. First admin and checks

In Portainer, open the **api** container's **Console** (`/bin/sh`), then run:

```bash
bun cli.js org bootstrap --yes
bun cli.js admin bootstrap --email you@example.org --name "Your Name" --yes
```

Then check:

- `https://portal.chalmerssangkor.se/api/auth/ok` answers `{"ok":true}`.
- The site loads, you can sign in, and a page refresh on a deep link works.
- **App Delivery → Workflows** lists csk-hub as healthy.

## 6. Prove GitOps works

Merge a docs-only commit here and confirm csk-hub doesn't restart. Its containers' uptime should
keep counting. Then try a real deployment PR.
