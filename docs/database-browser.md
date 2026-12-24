# Database page

[Drizzle Gateway](https://gateway.drizzle.team/) is a web page for looking into the apps' databases. There is
one per environment. Dev has none, because it only has demo data and starts over often.

| | Address | You can |
| --- | --- | --- |
| Production | `https://db.chalmerssangkor.se` | read |
| Staging | `https://staging-db.chalmerssangkor.se` | read, add, change and delete rows |

**An edit skips the app's own rules**, and there is [no backup](postgres.md#backups) to go back to. To change
something in production, use [the app's console](maintenance.md).

## Open it

1. Open the address and sign in with that environment's Hub. Hub admins and Webmästeriet get in, as in
   Grafana.
2. Enter `GATEWAY_PASSWORD` from `.secrets/drizzle-gateway.env`, or `.secrets/drizzle-gateway-staging.env`.
3. Choose a database. Klokkylen's tables are in the schema `klokkylen`, which you choose above the list of
   tables.

`permission denied for table …` means that the table is hidden, or that you tried to change something in
production. **Add database connection** isn't needed: every app is already in the list.

To close the page for everyone, stop the stack in Portainer. Start it there when it is needed again.

## Who can see what

```text
browser ─▶ Traefik ─▶ proxy (Hub sign-in) ─▶ gateway (its own password) ─▶ PostgreSQL, as csk_browser
```

- **Hub is asked again after 8 hours**, so someone who loses access there is out by then. To sign everyone out
  at once, [rotate](environment.md#rotate-a-generated-secret) `GATEWAY_COOKIE_SECRET`.
- **PostgreSQL decides what can be done**, not the page. The role `csk_browser` can read, and in staging change
  rows. It can never change a table's structure. A query is stopped after 30 seconds.
- **Some tables are hidden in every environment:** those with passwords, sessions, keys or sign-in codes, and
  members' messages to each other. `provision` in
  [the `postgres` stack](../infrastructure/postgres/compose.yml) recognizes most of them by their columns, and
  names the rest. The page still lists them, but can't open them.
- **A new table is hidden until `provision` has run again.** To show it, start the container `provision` in the
  `postgres` stack in Portainer.
- **Nothing is saved.** `gateway` keeps its settings in memory, so after a restart it asks for the password
  again. It can't reach the internet.
- **The log of `proxy` shows who used the page and when**, with their user ID in Hub, but not what they read or
  changed. Search for `{stack="drizzle-gateway"}` in [Grafana](observability.md#search).

Drizzle Gateway is free to use, but its code isn't open and we found no published licence terms. That is one more
reason for the limits above.

## Set it up

You need [access to Portainer and the secrets](getting-started.md), and to be an admin in both Hubs. Do staging
first.

1. **DNS:** ask for a CNAME from `staging-db.chalmerssangkor.se` and `db.chalmerssangkor.se` to
   `portainer.chs.se`.
2. **Get the current secrets**, on a new branch:

   ```bash
   git switch main && git pull
   git switch -c database-page-secrets
   scripts/csk secrets decrypt
   ```

   It says that `drizzle-gateway` isn't encrypted yet, which is right.
3. **Create the passwords:**

   ```bash
   scripts/secrets/generate-secrets.py
   scripts/secrets/generate-secrets.py --staging
   ```

   Each run says `written` for `drizzle-gateway` and `postgres`, and `unchanged` for the apps.
4. **Create the Hub clients.** Answer no when it asks to replace the clients that exist, and fill in the form for
   *Drizzle Gateway*:

   ```bash
   scripts/setup/wizard-hub-clients.sh --staging
   scripts/setup/wizard-hub-clients.sh
   ```
5. **Encrypt, commit and merge:**

   ```bash
   scripts/csk secrets encrypt staging
   scripts/csk secrets encrypt production
   git add secrets/ && python3 scripts/secrets/check-secrets.py
   git commit -m "Add the database page's secrets"
   git push -u origin HEAD
   gh pr create --fill
   ```

   Four files change: `drizzle-gateway` and `postgres` in both environments.
6. **After the merge, create the role in staging's PostgreSQL:**

   ```bash
   git switch main && git pull
   set -a && source .env && set +a
   scripts/csk portainer plan staging postgres-staging
   ```

   The plan should add `BROWSER_CAN_EDIT` and `BROWSER_PASSWORD`, and change nothing. Give its digest to `apply`:

   ```bash
   scripts/csk portainer apply staging postgres-staging --approve <digest>
   ```

   In Portainer, `provision` should have exited with code 0. PostgreSQL itself doesn't restart.
7. **Create the stack** with `scripts/setup/wizard-portainer-stack.sh`: staging, then
   `drizzle-gateway-staging`.
8. **Check** that the page asks for Hub and then for the password, that you can open `event` in Hub's database,
   and that `session` gives `permission denied`.
9. **Do steps 6 to 8 for production**, with the environment `production` and the stacks `postgres` and
   `drizzle-gateway`. Also check that saving a changed row gives `permission denied`.

## Maintain it

- **Update:** change the version and digest of `gateway` or `proxy` in
  [the Compose file](../infrastructure/drizzle-gateway/compose.yml). Take Gateway's digest from its version tag:
  `latest` has been older than the newest version. Read
  [oauth2-proxy's release notes](https://github.com/oauth2-proxy/oauth2-proxy/releases) for security fixes, since
  it is what keeps others out.
- **A new app:** add a `DATABASE_URL_<NAME>` for it there.
- **Rotate `BROWSER_PASSWORD`:** empty it in the `drizzle-gateway` file, then follow
  [the guide](environment.md#rotate-a-generated-secret). Send `postgres` first.
- **Allow edits in production:** `BROWSER_CAN_EDIT` is set by `scripts/secrets/generate-secrets.py`. This was
  decided against on purpose, so discuss it first.
