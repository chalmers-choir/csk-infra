# Test emails

Hub on dev and Bookie on staging and dev use [Mailpit](https://mailpit.axllent.org/) instead of sending
real email. It shows test messages at `https://mailpit.chalmerssangkor.se`. There is one, shared by staging and dev.
Hub on staging uses the SMTP settings in Portainer; when `EMAIL_MODE=smtp`, real mail is sent. Test with an address you own.

```text
Hub (dev) and Bookie (staging/dev) ─▶ mailpit ◀─ proxy (sign-in) ◀─ Traefik ◀─ browser
```

Production can't reach it, and Mailpit can't reach the internet, so nothing is passed on.

## Read an email

1. Open the address and choose **Sign in with CSK Hub**. It is production's Hub. Hub admins and Webmästeriet
   get in, as in Grafana.
2. Emails are marked **Staging** or **Dev**. Click the mark in the menu to see only those.
3. **Reload the page to see new emails.** They don't appear by themselves.

**When Hub is down**, sign in with the username `csk` and `MAILPIT_PASSWORD` from `.secrets/mailpit.env`.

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

You need [access to Portainer and the secrets](getting-started.md), and to be an admin in production's Hub. The
networks of staging and dev must exist.

1. **DNS:** a CNAME `mailpit.chalmerssangkor.se → portainer.chs.se`.
2. **Create the passwords**, on a new branch:

   ```bash
   scripts/csk secrets decrypt production
   scripts/secrets/generate-secrets.py
   ```

   It says `mailpit: written`, and `unchanged` for the others.
3. **Create the Hub client.** The script skips the apps that have one. For Mailpit, fill in Hub's form as it says:

   ```bash
   scripts/setup/wizard-hub-clients.sh
   ```
4. **Encrypt, commit and merge:**

   ```bash
   scripts/csk secrets encrypt production mailpit
   git add secrets/ && python3 scripts/secrets/check-secrets.py
   git commit -m "Add Mailpit's secrets"
   ```
5. **Create the stack** from an updated `main` with `scripts/setup/wizard-portainer-stack.sh`: production, then
   `mailpit`.
6. **Check** that `mailpit` and `proxy` are running and `password` has exited with code 0. Sign in both with Hub
   and with the password.

## Good to know

- **Hub is asked again after a day**, so someone who loses access there is out by then. To sign everyone out at
  once, [rotate](environment.md#rotate-a-generated-secret) `MAILPIT_COOKIE_SECRET`.
- **The apps can send to Mailpit but not read it.** It shows the inbox only to
  `proxy`, through a socket in the volume `inbox` and not over a network.
- **To update**, change the version and digest in [the Compose file](../infrastructure/mailpit/compose.yml).
  Read [oauth2-proxy's release notes](https://github.com/oauth2-proxy/oauth2-proxy/releases) for security fixes,
  since it is what keeps others out.
