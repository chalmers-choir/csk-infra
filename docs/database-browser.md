# Database page

[Drizzle Gateway](https://gateway.drizzle.team/) provides a browser view of selected tables. It is an
optional, on-demand tool, not part of any application's runtime. Dev has none.

| Environment | Address | Database role |
| --- | --- | --- |
| Production | `https://db.chalmerssangkor.se` | `csk_browser_readonly` |
| Staging | `https://staging-db.chalmerssangkor.se` | `csk_browser_staging` |

## Open it

1. In Portainer, start the matching `drizzle-gateway` stack.
2. Open its address and sign in with GitHub. Only members of
   [chalmers-choir/webmasters-active](https://github.com/orgs/chalmers-choir/teams/webmasters-active) may enter.
3. Enter the environment's `GATEWAY_PASSWORD`, from the maintainer's encrypted settings.
4. Choose a database. Klokkylen's tables are in the `klokkylen` schema.
5. Stop the stack in Portainer when you're done. It must not run unattended.

GitHub organization 2FA should be required. Team membership is checked at login, not continuously;
the proxy session expires after one hour. Stop the stack immediately if access needs to be revoked.
Rotate its cookie secret before starting again to invalidate existing sessions. Hub access does not
grant database access. There is no separate public route or emergency sign-in.

Only OAuth2 Proxy joins Traefik's network. Gateway has no published port or Traefik router, and only
joins the private proxy and environment database networks. Its own password protects it from other
containers on the database network; it is not a public alternative to GitHub sign-in. Gateway keeps
its settings in memory and loses them on restart. Logging records proxy access, not which rows were
read or changed. Gateway's source and licence terms are not public.

## What it can see

PostgreSQL enforces these permissions, even for queries entered directly in Gateway. The production
role has only SELECT; staging can also insert and update two reference tables, not delete rows.
Both roles have query and idle-transaction timeouts. Any edit skips application-level rules; prefer
the app's interfaces and [maintenance console](maintenance.md).

| Database | Read in both environments | Insert/update in staging |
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
migrations. If a table is absent, no grant is made.

## Set it up

Use staging first. You need authorization from a maintainer to set up the OAuth apps and access.
Do not use the old Hub client wizard.

1. Ask the DNS administrator to point `staging-db.chalmerssangkor.se` and
   `db.chalmerssangkor.se` at `portainer.chs.se`.
2. Confirm the GitHub organization requires 2FA and review members of `webmasters-active`.
   Create two organization-owned GitHub OAuth apps, one for each address. Set the corresponding
   homepage URL and authorization callback URL (the address plus `/oauth2/callback`). Approve
   organization access if GitHub requires it. The proxy requests only `user:email read:org`.
3. [Restore the secrets](secrets-cli.md#restore-the-files) and run
   `scripts/secrets/generate-secrets.py --staging` on a new branch. Fill in the staged Gateway's
   `GATEWAY_GITHUB_CLIENT_ID` and `GATEWAY_GITHUB_CLIENT_SECRET`. Leave the new browser credentials
   unique to this environment. Confirm the role is `csk_browser_staging`.
4. In the matching postgres settings, set `BROWSER_ENABLED=true` once approved. The generator copies
   the browser password from the Gateway's settings into that file. It defaults to disabled and
   cannot enable Gateway on dev. [Encrypt and merge the settings](environment.md#change-a-value).
5. [Plan and apply](environment.md#change-a-value) only the postgres-staging settings. Check that
   provision exits successfully. PostgreSQL itself does not need to restart.
6. Run `scripts/setup/wizard-portainer-stack.sh`, select staging then `drizzle-gateway-staging`.
   The wizard disables Git polling for this stack. Confirm no automatic updates or container restart
   policy can start it while stopped.
7. In a private browser, verify that unauthenticated requests see the proxy, a GitHub account
   outside the team is denied, and a team member can sign in and then enter the Gateway password.
   With synthetic staging data, check an allowed read, insert/update in a reference table,
   and rejection of a delete, auth-table read and structural change. Do not test against live
   personal records. Stop the stack.
8. Repeat for production using `scripts/secrets/generate-secrets.py`, `postgres` and
   `drizzle-gateway`, and verify the role is `csk_browser_readonly`. Check production read-only
   privileges without modifying actual records.

To disable database access as well as the page, stop the stack and set `BROWSER_ENABLED=false` in
the matching postgres settings. Plan/apply and verify provision completed. To rotate a password,
stop the page first and [rotate the secret](environment.md#rotate-a-generated-secret); send postgres
before Gateway. Restart it only when needed.

## Update it

After an approved change, explicitly redeploy the stopped stack from the reviewed Git revision in
Portainer before using it. Stop it again when finished. Review OAuth2 Proxy security releases and the
image digests first. Do not enable automatic Git polling for this stack.
