# Set up production from nothing

For a new server. Do the steps in order, since each needs the ones before it. To add one app to a
running server, see [Add a new app](add-an-application.md). [Staging](staging.md) and [dev](dev.md)
have pages of their own.

If the server replaces one with real data, plan how to move the data first. This guide starts empty.

## 1. What others provide

| What | From |
| --- | --- |
| A Portainer account with administrator access | GUD |
| Traefik with the external network `traefik_proxy`, the entrypoint `websecure` and the certificate resolver `letsencrypt`. Every Compose file uses these names | GUD |
| The server's address, today `portainer.chs.se` and `129.16.159.15` | GUD |
| DNS records for [the addresses](architecture.md#environments), each a CNAME to `portainer.chs.se`. The website's `chalmerssangkor.se` can't be a CNAME, so it needs an A record | whoever manages `chalmerssangkor.se` |
| Write access here, and admin access to the apps' repositories | an owner of `chalmers-choir` |

If GUD's names or address differ, change them here before you start.

## 2. Your own access and GitHub

1. Do [Getting started](getting-started.md).
2. Check that the [release bot](credentials.md#release-bot) and
   [`CSK_INFRA_TOKEN`](credentials.md#csk_infra_token) work, or create them.

## 3. Secrets

If `secrets/production/` has files, [restore them](secrets-cli.md#restore-the-files). They match the data in
any backup you have.

Then create what is missing. The script never replaces a value that exists:

```bash
scripts/secrets/generate-secrets.py
```

It ends with a list of what is still empty for each stack. The comments in `stack.env.example` say where
each value comes from. The Hub clients can wait until step 8.

[Encrypt, commit and merge](environment.md#change-a-value) the files. A stack is created from what is on
`main`, so there is nothing to send to Portainer yet.

## 4. How to create a stack

First check that every image can be downloaded. Then create each stack with the second script, from an
updated `main`:

```bash
scripts/setup/wizard-ghcr.sh
git switch main && git pull
scripts/setup/wizard-portainer-stack.sh
```

Choose the environment, the stack and the server, and confirm. The script reads the settings from `main`,
creates the stack and tells you which DNS record it needs. It never changes a stack that exists.

If it stops after creating the stack, look in Portainer before you run it again. You can also
[create a stack by hand](#create-a-stack-by-hand).

## 5. The shared PostgreSQL

1. Create the volume and the network on the server, once:

   ```bash
   docker volume create csk-postgres-data
   docker network create --internal csk-database
   ```

   Or in Portainer: a volume with that name and the driver `local`, and a network with that name, the
   driver `bridge` and **Isolated network** on. They are outside the stack so that removing the stack
   doesn't remove the data.
2. Create the stack `postgres`.
3. **Check** that `postgres` is healthy, and that `provision` exited with code 0 after logging
   `Provisioned:` and one database per app. If not, see [PostgreSQL](postgres.md#if-provision-fails).

## 6. The object storage

1. Create the stack `storage`.
2. **Check** that `setup` exited with code 0 after logging `Storage ready:` and one bucket per app, and that
   `https://s3.chalmerssangkor.se/` answers with an XML error from Garage. If not, see
   [file storage](storage.md#if-setup-fails).

[Log collection](observability.md#set-it-up) can be set up now or later. The apps start without it.

## 7. CSK Hub

Hub comes first, because the others sign in through it.

1. Make sure that `TRUSTED_PROXIES` has [Traefik's network](credentials.md#from-outside), then create the
   stack `csk-hub`.
2. **Check** that `migrate` exited with code 0 and that the other containers run.
3. Open the console of the `api` container in Portainer, with `/bin/sh`, and create the choir's structure
   and the first admin:

   ```bash
   bun cli.ts org bootstrap --yes
   bun cli.ts admin bootstrap "Your Name <you@example.org>" --yes
   ```

   The second command sends an activation link by email. With `EMAIL_MODE=log`, it prints the email in the
   console instead. Hub staging also uses its configured email mode and SMTP settings.
4. **Check** that `https://portal.chalmerssangkor.se/api/health` answers `"status":"ok"` and that you can
   sign in.
5. [Set up email](credentials.md#from-outside) before you invite anyone.

To reach a site before its DNS works, add `129.16.159.15 portal.chalmerssangkor.se` to `/etc/hosts` on
your own computer.

## 8. The other apps

1. [Create their Hub Login Clients](credentials.md#hub-sign-in-clients) and Bookie's separate
   [website refresh client](credentials.md#bookie-website-refresh). Encrypt and merge the settings.
   Do the same for `TRUSTED_PROXIES` in Bookie and Klokkylen.
2. Create the stacks `utantill`, `klokkylen`, `csk-bookie` and `chalmers-sangkor`.
3. **Check** each one: `migrate` exited with code 0, the site opens and you can sign in.
   `scripts/release/check-deployment.py production <app>` checks the version.
4. Try what the automatic checks don't cover:
   - **Website:** upload an image in its admin pages. The site is empty until content is imported. Point
     `chalmerssangkor.se` to the server only when it is ready to replace what is there.
   - **Bookie:** before selling tickets, set up [Mollie and email](credentials.md#from-outside), and buy a
     ticket.

## 9. Adding a new app later

See [Add a new app](add-an-application.md).

## Create a stack by hand

Only if the script in step 4 can't be used.

1. Under **App Delivery → Sources → Add new**, add a Git repository once: name `csk-infra`, URL
   `https://github.com/chalmers-choir/csk-infra`, no authentication, and polling every `5m`.
2. Under **Stacks → Add stack**, choose **Git Repository** and fill in:

   | Field | Value |
   | --- | --- |
   | Name | The [stack's name](architecture.md#environments), such as `postgres` or `csk-hub-staging` |
   | Source | `csk-infra` |
   | Repository reference | `refs/heads/main` |
   | Compose path | `infrastructure/<name>/compose.yml` or `base/<app>/compose.yml` |
   | Additional paths | For an app, `production/<app>/compose.yml` or `staging/<app>/compose.yml` |
   | GitOps updates | On, with polling every `5m` |
   | Re-pull image, Force redeployment | Off |

3. Load the variables from the stack's file in `.secrets/`, and deploy.

The names of the fields may differ between Portainer versions.
