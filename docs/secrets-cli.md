# Encrypted secrets

Every stack's settings are in `secrets/`, encrypted with [SOPS](https://github.com/getsops/sops) for the
maintainers' [age](https://github.com/FiloSottile/age) keys. You work with a readable copy in `.secrets/`,
which Git ignores. To change a value, follow [Change a setting or secret](environment.md). This page is
about access, and about restoring the files.

| Stack | Readable copy | Encrypted |
| --- | --- | --- |
| Hub in production | `.secrets/csk-hub.env` | `secrets/production/csk-hub.enc.env` |
| Hub in staging | `.secrets/csk-hub-staging.env` | `secrets/staging/csk-hub.enc.env` |
| Hub in dev | `.secrets/csk-hub-dev.env` | `secrets/dev/csk-hub.enc.env` |

## Set up access

1. **Create your key**, once per person. If you already have one, don't create another.

   ```bash
   umask 077
   mkdir -p "$HOME/.config/sops/age"
   age-keygen -o "$HOME/.config/sops/age/keys.txt"
   age-keygen -y "$HOME/.config/sops/age/keys.txt"
   ```

   The last line prints your **public** key, which starts with `age1`. The file itself is private. Never
   share it or put it in a repository, and keep a copy in your password manager.

2. **Send the public key to another maintainer**, who [adds you](#add-or-remove-a-maintainer).
3. **When that is merged**, pull `main` and load the path to your key. `.env` has it from the start:

   ```bash
   set -a && source .env && set +a
   ```

## Restore the files

Write the current values to `.secrets/`, for every environment or for one:

```bash
git switch main && git pull
scripts/csk secrets decrypt
scripts/csk secrets decrypt production
```

Add a stack's name last to restore only that one, such as `decrypt production csk-hub`.

**If the command ends with an error, it wrote nothing**, not even the files before the error. No message
at all means that everything is already up to date.

| Message | Meaning | What to do |
| --- | --- | --- |
| `Wrote .secrets/….env` | The file now has the committed values | Nothing |
| `Skipped, not encrypted yet: …` | The stack is new and has no committed values. The others were restored | Nothing, or [create its values](setup.md#3-secrets) if you are setting it up |
| `Kept ….env. Use --overwrite …` | Your file has other values than the committed ones, so it was left alone and the command stopped | [Choose which to keep](#when-your-files-differ) |
| `Missing ….enc.env` | The encrypted file isn't in your checkout. Either you deleted it, or you named a stack that has none yet | Restore it with `git restore secrets/`, or leave out the stack's name |
| `Recipient mismatch` | The file isn't encrypted for the keys in `.sops.yaml` | Pull `main`. If it remains, someone changed the keys without encrypting again |
| `SOPS decrypt failed …` | Your key can't open the file, or wasn't found | Load `.env`, and check that your public key is in `.sops.yaml` |

### When your files differ

`Kept csk-hub.env` protects changes that exist only on your computer. See which variables differ, without
showing their values:

```bash
scripts/csk secrets diff production csk-hub
```

`added` and `changed` are in your file, and `removed` is only in the committed one. Then choose:

- **Keep yours**, if you made the change on purpose:
  [encrypt and commit it](environment.md#change-a-value), and restore again.
- **Use the committed values**, if yours are old. This replaces your file without a backup. Type `yes`
  when it asks:

  ```bash
  scripts/csk secrets decrypt production csk-hub --overwrite
  ```

- **Decide later**, and restore only the stacks you need by naming them.

Without a stack's name, `--overwrite` asks about each file that differs. Answering anything but `yes` stops
the command, and then no file is replaced.

## Add or remove a maintainer

Everyone listed in [`.sops.yaml`](../.sops.yaml) can open the secrets of **all** environments.

1. Check with the person, over another channel, that the public key is theirs.
2. Restore every file, and make sure that nothing differs:

   ```bash
   scripts/csk secrets decrypt
   scripts/csk secrets diff
   ```

3. On a new branch, add or remove the public key in `age` in `.sops.yaml`. Keys are separated by commas
   in one string. Keep your own and the recovery key.
4. Encrypt everything again and check it:

   ```bash
   scripts/csk secrets encrypt
   git add .sops.yaml secrets/
   python3 scripts/secrets/check-secrets.py
   ```

5. Commit, open a pull request and merge it. Nothing has to be sent to Portainer.

**When someone leaves**, also remove their access to GitHub, Portainer and Hub. They can still open old
versions of the files, so [rotate every secret](credentials.md) they could read.

### The recovery key

One key belongs to no person, for when all maintainers have lost theirs. Create it on a trusted computer
that is offline, with `age-keygen -o <encrypted disk>/recovery.agekey`. Keep two encrypted copies in
different places, note privately who has them, and add only the public key here. Test now and then that it
opens the files.

## Commands

Each takes an environment and then a stack, both optional: `scripts/csk secrets diff staging csk-hub`.

| Command | What it does |
| --- | --- |
| `scripts/csk secrets decrypt` | Writes the committed values to `.secrets/`. Never replaces other values without `--overwrite` |
| `scripts/csk secrets encrypt` | Encrypts `.secrets/` to `secrets/`. Leaves files with unchanged values alone |
| `scripts/csk secrets diff` | Lists the names that differ from the last **commit**. Exits with 2 if any do |
| `scripts/csk secrets verify` | Checks that you have every committed value. `generate-secrets.py` runs it first |
| `python3 scripts/secrets/check-secrets.py` | Looks for readable secrets among the files you have added to Git |
| `scripts/csk portainer plan`, `apply` | [Send the values to Portainer](environment.md#change-a-value) |
| `scripts/csk check-sync` | [Compares every stack in Portainer with Git](environment.md#check-that-git-and-portainer-match) |

`check-secrets.py` recognizes setting files and private keys, but not a password pasted into some other
file. If a secret is ever pushed, rotate it. Removing the commit isn't enough.
