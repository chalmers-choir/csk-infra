# Test emails

Hub on dev and Bookie on staging and dev use [Mailpit](https://mailpit.axllent.org/) instead of sending
real email. It shows test messages at `https://mailpit.chalmerssangkor.se`. There is one, shared by staging and dev.
Hub on staging uses the SMTP settings in Portainer; when `EMAIL_MODE=smtp`, real mail is sent. Test with an address you own.

```text
Hub (dev) and Bookie (staging/dev) ─▶ mailpit ◀─ proxy (sign-in) ◀─ Traefik ◀─ browser
```

Production can't reach it, and Mailpit can't reach the internet, so nothing is passed on.

## Read an email

1. Open the address and choose **Sign in with GitHub**. Only members of `chalmers-choir/webmasters-active` get in.
2. Emails are marked **Staging** or **Dev**. Click the mark in the menu to see only those.
3. **Reload the page to see new emails.** They don't appear by themselves.

**When GitHub is down**, you cannot start a new Mailpit session. There is no password bypass.

Emails disappear after 7 days, when there are more than 1,000, and when the `mailpit` container is replaced
or restarted.

## Send an app's email here

The overlays for Bookie staging/dev and Hub dev set the `api` service's email server. The files win over the
variables in Portainer, so a real email account there is never used:

```yaml
EMAIL_MODE: smtp
SMTP_HOST: mailpit
SMTP_PORT: "1025"
SMTP_TLS: plaintext
SMTP_USERNAME: ""
SMTP_PASSWORD: ""
SMTP_FROM: bookie@staging-bookie.chalmerssangkor.se
```

The sender's address decides the mark: `staging-` or `dev-` after the `@`. For dev, the change arrives with the
app's [next deployment](dev.md#how-a-deployment-works).

## Set it up

You need [access to Portainer and the secrets](getting-started.md), and an organization owner to
create a dedicated GitHub OAuth App. The networks of staging and dev must exist.

1. **DNS:** a CNAME `mailpit.chalmerssangkor.se → portainer.chs.se`.
2. In the organization's [developer settings](https://github.com/organizations/chalmers-choir/settings/applications),
   create **CSK Mailpit** as its own OAuth App with homepage `https://mailpit.chalmerssangkor.se` and
   callback `https://mailpit.chalmerssangkor.se/oauth2/callback`. Approve its organization access if
   necessary. It requests only `user:email` and `read:org`; the team is fixed in Compose.
3. Restore production's secrets, fill `MAILPIT_GITHUB_CLIENT_ID` and `MAILPIT_GITHUB_CLIENT_SECRET`
   in `.secrets/mailpit.env`, and generate a cookie key with `openssl rand -hex 16`. Do not reuse
   another service's client secret or cookie key.
4. Encrypt, review, commit and merge the settings:

   ```bash
   scripts/csk secrets encrypt production mailpit
   git add secrets/ && python3 scripts/secrets/check-secrets.py
   git commit -m "Add Mailpit's secrets"
   ```
5. Create the stack with `scripts/setup/wizard-portainer-stack.sh`: production, then `mailpit`.
6. **Check:** `mailpit` and `proxy` are running. A fresh browser must show GitHub sign-in, with no
   password form. Sign in as an operator; an organization member outside the team must be refused.
   A signed-out request to the inbox API must not disclose email. Send a synthetic email via a dev
   app and confirm it appears in the inbox.

## Good to know

- **GitHub is asked again after four hours**, so someone who loses team access is out by then. To sign everyone out at
  once, [rotate](environment.md#rotate-a-generated-secret) `MAILPIT_COOKIE_SECRET`.
- **The apps can send to Mailpit but not read it.** It shows the inbox only to
  `proxy`, through a socket in the volume `inbox` and not over a network.
- **To update**, change the version and digest in [the Compose file](../infrastructure/mailpit/compose.yml).
  Read [oauth2-proxy's release notes](https://github.com/oauth2-proxy/oauth2-proxy/releases) for security fixes,
  since it is what keeps others out.

To renew the OAuth secret, generate a new one in GitHub, update the stack using [Change a value](environment.md#change-a-value), test sign-in and then revoke the old secret. See [OAuth2 Proxy GitHub configuration](https://oauth2-proxy.github.io/oauth2-proxy/configuration/providers/github/).
