# Database page

[Drizzle Gateway](https://gateway.drizzle.team/) provides a browser view of selected tables. It is an
optional, on-demand tool, not part of any application's runtime. There are two stacks: production and
a shared non-production page for staging and DEV.

| Environment | Address | Database role |
| --- | --- | --- |
| Production | `https://db.chalmerssangkor.se` | `csk_browser_readonly` |
| Staging | `https://staging-db.chalmerssangkor.se` | `csk_browser_staging` |
| DEV | same non-production page | `csk_browser_dev` |

## Open it

1. In Portainer, start the matching `drizzle-gateway` stack.
2. Open its address and sign in with GitHub. Only members of
   [chalmers-choir/webmasters-active](https://github.com/orgs/chalmers-choir/teams/webmasters-active) may enter.
3. Enter the environment's `GATEWAY_PASSWORD`, from the maintainer's encrypted settings.
4. Choose a database, prefixed `PRODUCTION_`, `STAGING_` or `DEV_`. Klokkylen's tables are in the
   `klokkylen` schema. The DEV connections remain inaccessible until their role is enabled.
5. Stop the stack in Portainer when you're done. It must not run unattended.

GitHub organization 2FA should be required. Team membership is checked at login, not continuously;
the proxy session expires after one hour. Stop the stack immediately if access needs to be revoked.
Rotate its cookie secret before starting again to invalidate existing sessions. Hub access does not
grant database access. There is no separate public route or emergency sign-in.

Only OAuth2 Proxy joins Traefik's network. Gateway has no published port or Traefik router, and only
joins the private proxy and relevant database networks. The production page joins only production; the
non-production page joins staging and DEV and uses network-qualified names with separate database roles
and passwords. Its own password protects it from other
containers on the database network; it is not a public alternative to GitHub sign-in. Gateway keeps
its settings in memory and loses them on restart. Logging records proxy access, not which rows were
read or changed. Gateway's source and licence terms are not public.

## What it can see

PostgreSQL enforces these permissions, even for queries entered directly in Gateway. The production
role has only SELECT; staging and DEV can also insert and update two reference tables, not delete rows.
All roles have query and idle-transaction timeouts. Any edit skips application-level rules; prefer
the app's interfaces and [maintenance console](maintenance.md).

| Database | Read in all environments | Insert/update in staging and DEV |
| --- | --- | --- |
| Hub | `group`, `choir`, `section`, `absence_reason` | none |
| Bookie | `events`, `performances`, `venues` | `venues` |
| Klokkylen | `products`, `product_barcodes`, `product_tags`, `tags` | `tags` |
| Website | `bookie_feed_snapshot` | none |
| Utantill | no browser access | none |

New tables are denied by default. Credentials, shared auth sessions, login/logout replay tables,
members, messages, payments, bookings, scores, recordings, storage metadata, and the migration ledger
are excluded. PostgreSQL system catalogs may still reveal table names; this is not protection against
metadata discovery. The page may list tables it cannot open.

Review the contents before adding a table to the explicit allowlist in
[PostgreSQL provision](../infrastructure/postgres/compose.yml). Rerun provision to refresh grants after
migrations. If a table is absent, no grant is made. DEV migrations refresh the same allowlist through an
owner-only database routine after replacing schemas. It cannot enable login; that remains an explicit
PostgreSQL stack setting.

## Set it up

Use staging first. Leave the production stack absent/stopped and the production database role disabled
until staging acceptance and a separate maintainer approval. DEV also stays disabled for the initial test. Do not use the Hub client wizard.

1. **DNS:** ask the DNS administrator to add `staging-db.chalmerssangkor.se → CNAME portainer.chs.se`.
2. In the organization's [developer settings](https://github.com/organizations/chalmers-choir/settings/applications),
   create an organization-owned **OAuth App**:

   | | Value |
   | --- | --- |
   | Application name | CSK Drizzle Gateway (Staging) |
   | Homepage URL | `https://staging-db.chalmerssangkor.se` |
   | Authorization callback URL | `https://staging-db.chalmerssangkor.se/oauth2/callback` |

   Generate a new client secret. The proxy requests only `user:email read:org`; approve access to the
   organization if necessary, and confirm organization 2FA and membership of `webmasters-active`.
   Do not reuse Grafana or Mailpit's OAuth credentials.
3. After this code is merged, restore the current staging settings and generate the new ones on a branch:

   ```bash
   git switch main && git pull
   git switch -c drizzle-gateway-staging-settings
   scripts/csk secrets decrypt staging
   scripts/secrets/generate-secrets.py --staging
   ```

   In `.secrets/drizzle-gateway-staging.env`, enter the OAuth client ID and secret as
   `GATEWAY_GITHUB_CLIENT_ID` and `GATEWAY_GITHUB_CLIENT_SECRET`. The generator fills
   `BROWSER_PASSWORD`, `GATEWAY_PASSWORD` and `GATEWAY_COOKIE_SECRET`, plus the staging hostname,
   router, network and role. Confirm `GATEWAY_DATABASE_ROLE=csk_browser_staging`,
   `GATEWAY_DATABASE_LABEL=STAGING` and `DATABASE_NETWORK=csk-staging-database`. Leave
   `DEV_BROWSER_PASSWORD` empty until DEV access is approved. The password must match the generated
   `BROWSER_PASSWORD` in `.secrets/postgres-staging.env`; set `BROWSER_ENABLED=true` there.
   Never print or commit a plaintext credential. Encrypt only those two stack files:

   ```bash
   scripts/csk secrets encrypt staging drizzle-gateway
   scripts/csk secrets encrypt staging postgres
   git add secrets/staging/drizzle-gateway.enc.env secrets/staging/postgres.enc.env
   python3 scripts/secrets/check-secrets.py
   git commit -m "Configure staging database page"
   git push -u origin HEAD
   gh pr create --fill
   ```

   Review and merge that settings PR, not any unrelated regeneration.
4. Send the approved settings to staging PostgreSQL. First review the plan separately:

   ```bash
   git switch main && git pull
   set -a && source .env && set +a
   scripts/csk portainer plan staging postgres-staging
   ```

   Expect only `BROWSER_ENABLED` and `BROWSER_PASSWORD`. Apply using the plan's displayed digest:

   ```bash
   scripts/csk portainer apply staging postgres-staging --approve <digest>
   ```

   Check that `provision` exits successfully. PostgreSQL itself does not need to restart.
5. Run `scripts/setup/wizard-portainer-stack.sh` and select **staging**, then **drizzle-gateway-staging**.
   The wizard uses the approved encrypted settings, private staging and DEV database networks and
   public Traefik route. Both external networks must exist; the DEV database itself may be offline.
   The initial DEV connections cannot sign in, and staging is independent of them. Confirm Git polling is disabled and no automatic restart can start it while stopped.
6. In a private browser, verify that unauthenticated requests see the proxy, a GitHub account
   outside the team is denied, and a team member can sign in and then enter the Gateway password.
   With a synthetic test venue or tag, check a permitted read and insert/update, and rejection of
   delete, an auth-table read and schema change. Remove the test data through the application's
   normal interface. Do not test against personal records. Stop the stack and confirm the hostname
   no longer serves the database page.
7. **After staging acceptance:** [enable the DEV connections](#add-dev-access), if approved. No new hostname
   or GitHub OAuth App is needed.
8. **Only after staging acceptance and explicit approval:** create the separate **CSK Drizzle Gateway (Production)**
   OAuth App, with homepage `https://db.chalmerssangkor.se` and callback
   `https://db.chalmerssangkor.se/oauth2/callback`. Add the production DNS record, generate and encrypt
   production settings separately, confirm `csk_browser_readonly`, `GATEWAY_DATABASE_LABEL=PRODUCTION` and the production network,
   and repeat the setup for `postgres` and `drizzle-gateway`. Verify SELECT-only privileges without
   editing any actual records. Stop the production page when finished.

To disable database access as well as the page, stop the stack and set `BROWSER_ENABLED=false` in
the matching postgres settings. Plan/apply and verify provision completed. To rotate a password,
stop the page first and [rotate the secret](environment.md#rotate-a-generated-secret); send postgres
before Gateway. Restart it only when needed.

## Add DEV access

The shared page uses separate DEV database credentials. Keep the production settings unchanged.
Restore DEV settings, generate the new browser password with
`scripts/secrets/generate-secrets.py --dev` and set `BROWSER_ENABLED=true` in
`.secrets/postgres-dev.env`. Restore the staging Gateway settings and copy only that password into
`DEV_BROWSER_PASSWORD` in `.secrets/drizzle-gateway-staging.env`. Do not print either credential or
share it outside the secrets workflow.

Encrypt only the two affected files:

```bash
scripts/csk secrets encrypt dev postgres
scripts/csk secrets encrypt staging drizzle-gateway
git add secrets/dev/postgres.enc.env secrets/staging/drizzle-gateway.enc.env
python3 scripts/secrets/check-secrets.py
```

Commit, review and merge the settings. Plan and apply `postgres-dev` with
`scripts/csk portainer plan dev postgres-dev`, then the corresponding approved apply. Confirm provision
completed. Start the staging Gateway, plan/apply its updated settings and test explicitly named
`DEV_` connections using synthetic data. Confirm the `STAGING_` connections still work. Stop the
Gateway. After a DEV reset, the latest migration runner restores the allowed grants automatically;
otherwise rerun PostgreSQL's provision before opening the page.

## Update it

After an approved change, explicitly redeploy the stopped stack from the reviewed Git revision in
Portainer before using it. Stop it again when finished. Review OAuth2 Proxy security releases and the
image digests first. Do not enable automatic Git polling for this stack.
