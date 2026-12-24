# Add a new app

For giving an app its place in staging and production. The app must follow the
[application contract](https://github.com/chalmers-choir/.github/blob/main/docs/application-contract.md) and
have published its first images.

## 1. Describe the stack

In one pull request, copy the files of a similar app. Utantill has one image, and Bookie has separate API and
web images.

1. **`base/<app>/compose.yml`** and **`base/<app>/stack.env.example`**. Give the Traefik router a name no other
   stack uses. Keep the names of the shared variables, so that the scripts can fill them in.
2. **`production/<app>/compose.yml`** and **`staging/<app>/compose.yml`**, with the first version of each image.
   Give every service a `mem_limit`, the same in both. Start with
   [the limits of similar apps](architecture.md#memory-limits), and compare with what it uses in staging.
   Add `dev/<app>/compose.yml` if it should be on dev.
3. **The database and bucket** come from the list `APPS` in `scripts/secrets/generate-secrets.py`. Add
   the app and its database `csk_<app>`. The script then creates the passwords and keys, and
   adds them to PostgreSQL and file storage.

## 2. Tell the scripts about it

| File | Add |
| --- | --- |
| `scripts/secrets/generate-secrets.py` | Its addresses in staging and dev, in `preview_default`. Any new kind of generated secret, in `fill` |
| `scripts/release/releases.py` | A line in `APPS`: its subdomain, whether it has a separate web image, and its folder with migrations if it isn't `apps/api/drizzle` |
| `scripts/setup/wizard-infra-token.sh` | Its repository, in both lists |
| `scripts/setup/wizard-hub-clients.sh` | Its Hub client, in `stacks` and as a `client` line, and one more in `TOTAL_STAGES` |
| `.github/workflows/propose-deployment.yml`, `check-deployment.yml` | Its name, in the list of apps |

For dev, also add it to `scripts/dev/dev_images.py`, `.github/workflows/pin-dev.yml` and the list of files in
`scripts/setup/wizard-portainer-stack.sh`, and
[set up its workflow](https://github.com/chalmers-choir/.github/blob/main/docs/shared-dev.md#set-it-up-for-an-application).

Run [the checks](emergency.md#checks) and the tests, `scripts/tests/test_*.py`.

## 3. Create its secrets

[Restore the current files](secrets-cli.md#restore-the-files), then:

```bash
scripts/secrets/generate-secrets.py
scripts/secrets/generate-secrets.py --staging
scripts/csk secrets encrypt production
scripts/csk secrets encrypt staging
```

Fill in what the script lists as empty before you encrypt. This also changes the `postgres` and `storage`
files, which now include the app. Commit everything in the same pull request, and merge it.

## 4. Create it, staging first

1. [Send](environment.md#change-a-value) `postgres-staging` and `storage-staging` to Portainer. Check that
   `provision` logs `Ready: csk_<app>` and `setup` logs the new bucket.
2. Run `scripts/setup/wizard-ghcr.sh`, which checks that the images are public.
3. Run `scripts/setup/wizard-portainer-stack.sh` for the new stack, and add the DNS record it shows.
4. [Create its Hub client](credentials.md#hub-sign-in-clients) if it has sign-in.
5. Check that you can open it, sign in and upload a file.

Then do the same for production.

## 5. Connect its releases

Follow [Release setup](https://github.com/chalmers-choir/.github/blob/main/docs/release-setup.md#an-application)
from the step about the token. Add the app to [the addresses](architecture.md#environments) here, and to
[Grafana's dashboard](observability.md#dashboards), and its database to the
[database page](database-browser.md#maintain-it).
