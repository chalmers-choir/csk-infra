# Staging

Staging runs every release before production does. It uses the same Compose files, with
[its own version file, addresses](architecture.md#how-a-stack-is-put-together) and secrets, and a memory
limit on each container so that a bad version can't take memory from production. Use made-up data only.

Releases reach staging [by themselves](releases.md).

## How its settings differ

`scripts/secrets/generate-secrets.py --staging` fills in everything that differs, and creates separate passwords
and keys. These are the ones to be careful with:

| Stack | Setting |
| --- | --- |
| All apps | Hub clients are registered in staging's Hub, never in production's |
| `csk-hub-staging` | Uses the stack's `EMAIL_MODE` and `SMTP_*` settings. Set `EMAIL_MODE=smtp` with valid SMTP credentials to send real email. Test only with addresses you own. |
| `csk-bookie-staging` | Emails go to [Mailpit](mailpit.md). `EMAIL_MODE` and `SMTP_*` in Portainer are ignored |
| `csk-bookie-staging` | No `MOLLIE_LIVE_API_KEY`, only the test key |

## Set it up from nothing

The steps are the same as [for production](setup.md), with these differences. Choose **staging** in the
scripts, and add `-staging` to the stacks' names.

1. **Secrets:** production's files must exist first, since `TRUSTED_PROXIES` is copied from them. Then run
   `scripts/secrets/generate-secrets.py --staging`, fill in what is empty, and encrypt and merge `staging`.
2. **PostgreSQL:** create a separate volume and network before the stack `postgres-staging`:

   ```bash
   docker volume create csk-staging-postgres-data
   docker network create --internal csk-staging-database
   ```

3. **File storage:** create `storage-staging`. Its volumes are separate by themselves.
4. **Hub:** create `csk-hub-staging` and its first admin.
5. **The other apps:** run `scripts/setup/wizard-hub-clients.sh --staging` and the
   [Bookie service-client wizard](credentials.md#bookie-website-refresh) with `--staging`.
   Encrypt and merge, then create the stacks.
