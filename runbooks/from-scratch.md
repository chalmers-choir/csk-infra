# Set everything up from scratch

The order to follow on a new host, or after losing everything, with every account and credential
involved. The detailed steps live in the other runbooks; this page says which, and in what order.

Record each credential's **owner and expiry date in the password manager entry** that holds it.
This repository is public, so names and dates don't go here.

## 1. What others provide

Ask for these first. Nothing below works without them.

| What | From | Needed for |
| --- | --- | --- |
| A Portainer account with administrator access, Portainer 2.4x or later | GUD, who runs the Docker host | every step in Portainer |
| Traefik on the host: external network `traefik_proxy`, entrypoint `websecure`, certificate resolver `letsencrypt` | GUD | HTTPS for every site; the names appear in each Compose file's labels |
| The host's address: `portainer.chs.se`, `129.16.159.15` | GUD | DNS records |
| DNS for `chalmerssangkor.se`: one record per hostname | whoever administers the domain | each `PUBLIC_HOST` and `s3.chalmerssangkor.se` |
| Write access to `chalmers-choir/csk-infra` and admin on each app repository | an owner of `chalmers-choir` and of the app repositories | merging deployments, setting secrets |

If Traefik's names differ, change them in every Compose file before deploying.

## 2. GitHub tokens and variables

| Credential | What it does | How | Expires |
| --- | --- | --- | --- |
| Registry token (classic, only `read:packages`) | Portainer pulls the app images | [portainer-setup.md](portainer-setup.md) step 0 | when you choose; renew as in [deployment.md](deployment.md#the-registry-token) |
| `CSK_INFRA_TOKEN` (fine-grained, `csk-infra` only, *Actions: Read and write*) in each app repository | a published release opens the deployment PR here | [deployment.md](deployment.md#the-token-that-lets-apps-propose-deployments) | when you choose |
| `CSK_INFRA_REPO` variable in each app repository (`chalmers-choir/csk-infra`) | tells the app where this repository is | `gh variable set CSK_INFRA_REPO -R <owner>/<app> --body chalmers-choir/csk-infra` | never |
| csk-infra: **Settings → Actions → General → Workflow permissions**, allow creating pull requests | the deployment workflow opens PRs | [deployment.md](deployment.md#the-token-that-lets-apps-propose-deployments) | never |
| `VAPID_PUBLIC_KEY` variable in `liamcco/csk-hub` | built into Hub's web image for push notifications | step 3 below prints it when it makes a new pair | never; a new pair needs a new Hub release |

## 3. Generate the secrets

From your csk-infra checkout:

```bash
scripts/generate-secrets.sh
```

It writes `.secrets/<stack>.env` for every stack (gitignored, readable only by you), generating
every random value: database passwords, auth and cookie secrets, Garage's secrets, S3 keys and
Hub's VAPID pair. Passwords that two stacks share, like each app's database passwords and the
postgres stack's `DATABASES`, match. Running it again keeps every existing value, so it's also
how you pick up a variable a stack gained later.

If it made a new VAPID pair, set `VAPID_PUBLIC_KEY` as it says and release Hub before deploying
it. Copy the files to the password manager.

## 4. Portainer and the shared stacks

1. [portainer-setup.md](portainer-setup.md) steps 1 and 2: the Git source and the GHCR registry.
2. [postgres.md](postgres.md), *First setup*: the volume, the network and the `postgres` stack.
3. [storage.md](storage.md), *First setup*: the `storage` stack and its DNS record.

## 5. Hub

[portainer-setup.md](portainer-setup.md) steps 4 to 7: the csk-hub stack, its DNS record, the
first organisation and admin, and a check that GitOps works. Fill in `TRUSTED_PROXIES` from the
host first; the generated file leaves it empty.

Hub sends no email until SMTP is set (`EMAIL_MODE=log` writes invites to its log instead). Set it
before inviting anyone, from the account in the table below.

## 6. The other apps

[portainer-setup.md](portainer-setup.md) step 8, one app at a time. For each, create its Hub sign-in
client under **Admin → OIDC clients** with the callback the step lists, and paste the client ID
and secret into its stack. The other apps run without sign-in until then.

## 7. Outside accounts

Each app works without these, with the feature turned off. Set them before the feature goes live.

| Credential | Stack | What without it | From |
| --- | --- | --- | --- |
| SMTP login (`SMTP_*`, `EMAIL_MODE=smtp`) | csk-hub | invites and notifications are only logged | the choir's mail account |
| Mollie live and test API keys | csk-bookie | no ticket checkout | the choir's Mollie account, *Developers → API keys* |
| SMTP login (`SMTP_*`) | csk-bookie | no ticket emails | the choir's mail account |
| PostHog project token | chalmers-sangkor | no analytics | the choir's PostHog project (optional) |

## 8. Afterwards

- Each password manager entry says who owns it and when it expires.
- Backups aren't set up yet: see [postgres.md](postgres.md#backups-next-step). Do them before real
  data arrives, and certainly before Bookie sells tickets.
