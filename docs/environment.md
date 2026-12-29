# Change a setting or secret

For example a password, an API key or an email server. You need to have done
[Getting started](getting-started.md).

A stack's settings are environment variables. Their names and meanings are in the stack's
`stack.env.example`, and their values are encrypted in `secrets/`. Portainer keeps its own copy of the
values, so a change is done in both places: first here, then sent to Portainer.

## Change a value

This example changes Hub's settings in production. For staging or dev, replace `production` with
`staging` or `dev`, and add that suffix to the file and the stack: `csk-hub-staging`.

1. **Start from the current values:**

   ```bash
   git switch main && git pull
   git switch -c change-hub-email
   scripts/csk secrets decrypt production
   ```

   If it stops with `Kept …`, your computer has values that differ.
   [Sort that out first](secrets-cli.md#when-your-files-differ).

2. **Edit `.secrets/csk-hub.env`.** Write one `NAME=value` per line, without comments. Some values must
   match in two stacks, so [let the script change those](#rotate-a-generated-secret).

3. **Check the names of what you changed**, then encrypt it:

   ```bash
   scripts/csk secrets diff production csk-hub
   scripts/csk secrets encrypt production csk-hub
   ```

4. **Commit and open a pull request.** Run the check before you commit, because the repository is public
   and CI runs only after you push:

   ```bash
   git add secrets/
   python3 scripts/secrets/check-secrets.py
   git commit -m "Change Hub's email settings"
   git push -u origin HEAD
   gh pr create --fill
   ```

5. **After it is merged, send it to Portainer.** Merging alone doesn't change the running app.

   ```bash
   git switch main && git pull
   set -a && source .env && set +a
   scripts/csk portainer plan production csk-hub
   scripts/csk portainer apply production csk-hub --approve <digest>
   ```

   The plan names what will change and ends with a digest. If it is what you expect, give that digest to
   `apply`, which restarts the containers that use the settings.

6. **Check the app**, and its containers in Portainer.

Good to know about `plan` and `apply`:

- They send what is committed, not what is in `.secrets/`.
- An empty or removed variable leaves Portainer's value alone. To clear one, remove it in Portainer too.
- `Plan changed. Review a new plan.` means that something changed after the plan. Make a new one.
- In an emergency, add `--local` to both to send `.secrets/` directly. Encrypt and commit it afterwards,
  or the next person will undo it.

## Check that Git and Portainer match

They differ if a merged change was never sent, or if someone changed a value in Portainer. Nothing warns
about it, so check now and then, and before a big release:

```bash
git switch main && git pull
set -a && source .env && set +a
scripts/csk check-sync
```

It changes nothing and shows only names, never values. Add an environment, and then a stack, to check less:
`scripts/csk check-sync production csk-hub`.

Each stack that differs is listed with its variables, followed by what to do about them. The apps run with
Portainer's values, so if an app works, find out why Git differs before you send Git's value. Be extra
careful with `MESSAGE_ENCRYPTION_KEYS` and the other [generated secrets](credentials.md#generated-secrets).

It exits with 0 if everything matches, 2 if something differs, and 1 if it couldn't compare every stack.

## Rotate a generated secret

For database passwords, file storage keys and the other secrets that
[the script generates](credentials.md#generated-secrets). It also copies a password or key to the
PostgreSQL or storage stack, which must have the same one.

1. Do step 1 above. [Look up the secret](credentials.md#generated-secrets) to see what rotating it does
   to users.
2. In the app's file, empty the variable, such as `POSTGRES_PASSWORD=`. Then encrypt and commit. The
   script refuses to run while `.secrets/` differs from the last commit.

   ```bash
   scripts/csk secrets encrypt production csk-hub
   git add secrets/ && git commit -m "Clear Hub's database password"
   ```

3. Generate the new value, then encrypt every stack that changed:

   ```bash
   scripts/secrets/generate-secrets.py
   scripts/csk secrets encrypt production
   git add secrets/ && python3 scripts/secrets/check-secrets.py
   git commit -m "Rotate Hub's database password"
   ```

   For staging, use `scripts/secrets/generate-secrets.py --staging`, and for dev `--dev`.

4. Open a pull request, merge it, and send it to Portainer as in step 5 above. **Start with `postgres` or
   `storage`**, then the app. After a new database password, the app can't reach its database until both
   are done, so choose a quiet time.
5. For file storage, [delete the old key](storage.md#replace-a-key).
6. Delete the `.bak` files that the script left in `.secrets/`. They hold the old values.

**Utantill's storage key is an exception.** The script would put the old key back, so in step 2 type a new
one instead of emptying it: `GK` followed by the output of `openssl rand -hex 12` as
`S3_ACCESS_KEY_ID`, and the output of `openssl rand -hex 32` as `S3_SECRET_ACCESS_KEY`.

## Adding, changing or removing a variable

When an app starts or stops reading a variable. The app's pull request updates its own `.env.example`,
and its description says what to set. The release notes link to it. Here, do this **before** you merge the deployment:

1. **Add the name.** In `base/<app>/compose.yml`, write `${NAME:?Set NAME}` if the app needs it, so that a
   missing value stops the deployment, or `${NAME:-default}` if it is optional. Add it to
   `stack.env.example` with a comment that says where the value comes from. If a variable belongs
   exclusively to DEV, pass it in the app's `dev/<app>/compose.yml` overlay instead; still declare it
   in that app's example and add its value only to DEV.
2. **Add the values** for both staging and production. Run `scripts/secrets/generate-secrets.py`, and again with
   `--staging`. It adds the new names and lists those you must fill in. Encrypt them.
3. **Open a pull request** with all of it. `scripts/validation/check-env.py` checks that the names match.
4. **Send the values to Portainer from your branch, before you merge**, for staging and production. The
   files in `base/` reach both at once, and a missing required value stops the deployment. The version
   that runs now ignores the new variable.
5. **Merge it, then the deployment.**

If the name stays but the value must change together with the version, put the change in the deployment's
own pull request. Starting the same deployment again replaces its branch, so add your commit last.

**To remove a variable**, wait until no environment runs a version that reads it. Remove it from
`compose.yml` and `stack.env.example`, run the script as in step 2, and merge. Then remove it from the
stack in Portainer.

If staging or dev needs another default than production, add it to `preview_default` in
`scripts/secrets/generate-secrets.py`. To have a new secret generated, add it to `fill` there.
