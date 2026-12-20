# Stack secrets with SOPS and age

Run from the repository root with Python 3.9+, Git, SOPS 3.13.3 and age 1.4.
On macOS use `brew install sops age`. Each recipient can decrypt **all environments**.
The repository is public. Stack names, variable names, empty values, recipients and
change history are visible. Never commit plaintext, identities or the Portainer token.

## Set up access

Each maintainer generates their own identity once, outside the checkout.

```bash
umask 077
mkdir -p "$HOME/.config/sops/age"
export SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/keys.txt"
age-keygen -o "$SOPS_AGE_KEY_FILE"
age-keygen -y "$SOPS_AGE_KEY_FILE"
```

Share only the public `age1…` line. Export the file path again in new shells.
For an existing identity, skip generation. Verify public keys with their owners independently.

Generate a separate recovery identity on a trusted offline machine with
`age-keygen -o /path/on/encrypted-media/recovery.agekey`. Keep two encrypted offline
copies in separate controlled locations and document custody privately. Bring back only
the public recipient. Test recovery on an offline checkout using that identity.

For first setup, fill the empty `age` string in [.sops.yaml](../.sops.yaml) with the
maintainer and recovery public keys separated by commas. Keep the JSON syntax (valid YAML)
and single creation rule. The empty template deliberately fails encryption.

## Encrypt and review

For migration, start with the authoritative `.secrets/*.env` files. Back them up securely.
**Skip generation and decryption** on this machine. For later edits, start from a current
checkout and recovered files. Edit locally or run `scripts/wizard-hub-clients.sh`
(add `--staging` for staging). The wizard only writes local credentials.

```bash
scripts/csk secrets encrypt
git add -- .sops.yaml secrets/
python3 scripts/check-secrets.py
git diff --cached --stat
git diff --cached -- .sops.yaml secrets/
git commit -m "Update encrypted stack environments"
git push -u origin HEAD
scripts/csk secrets diff
```

Review recipient changes and file names before pushing. Use the usual PR review and merge.
The index check also runs in CI. Run it **before committing** because CI runs after publication.
It detects plaintext dotenv paths, private age markers and malformed ciphertext structure.
It cannot authenticate encrypted contents or detect every secret in arbitrary text.

All secrets commands accept an optional environment and then a stack, for example
`scripts/csk secrets encrypt staging csk-hub`. This maps `.secrets/csk-hub-staging.env`
to `secrets/staging/csk-hub.enc.env`. Production uses `.secrets/csk-hub.env`.
Without filters, all stack files are required. Use simple single-line `NAME=value`
assignments matching the example. Comments are omitted. Empty and omitted keys stay distinct.
Encryption verifies a round trip before replacement and skips unchanged values and recipients.
Decrypt treats a local file with the same values as current, even if its comments or line order
differ. The generated and encrypted files omit comments and blank lines.
`scripts/csk secrets verify staging` checks that every committed encrypted key has the same
value in the corresponding local file. It allows additional local keys and prints key names,
never values, when recovery is needed. `generate-secrets.sh` runs this check before generating.

`scripts/csk secrets diff` compares local values with **HEAD**, so run it before encrypting
to review changed names on subsequent edits. Exit 0 means equal, 2 means differences,
and 1 indicates a processing error, including a missing initial commit.

## Recover or change access

Clone the repository, check out the reviewed commit and export `SOPS_AGE_KEY_FILE`
pointing to an authorized identity. Run `scripts/csk secrets decrypt` and then
`scripts/csk secrets diff`. Decrypt reads the checkout. Differing local files require
`--overwrite` and typing `yes` per file. Keep local storage private, avoid synced directories,
shell tracing and editor backups. Recovery uses private temporary files alongside the
destination and atomic replacement. Remove leftover plaintext after interruptions and
generator backups after verification. Keep `.secrets/` mode 700 and files mode 600.

To add or remove a maintainer, first recover all files from a clean checkout and verify
a zero diff. Edit the public list, retain recovery and your own access, then run the full
encrypt and review sequence. Changed recipients trigger fresh encryption of every affected
file. Test with the new identity. Old commits, clones and prior plaintext remain readable
to former recipients. To end access, revoke their operational accounts and **rotate every
credential they could read** at its issuer and in all affected stacks. Follow
[credentials.md](credentials.md) for ordering. Initial migration requires no rotation.

## Deploy an existing stack

Use the reviewed commit on updated main. Set the HTTPS origin and enter the API token
privately. Start with staging.

```bash
export PORTAINER_URL='https://portainer.example.org'
PORTAINER_API_KEY="$(python3 -c 'from getpass import getpass; print(getpass("Portainer API token: "))' </dev/tty)"
export PORTAINER_API_KEY
scripts/csk portainer plan staging csk-hub-staging
scripts/csk portainer apply staging csk-hub-staging --approve DIGEST
scripts/csk portainer plan production csk-hub
scripts/csk portainer apply production csk-hub --approve DIGEST
unset PORTAINER_API_KEY
```

Review each plan separately and replace DIGEST with its digest on the same machine.
The CLI decrypts committed ciphertext in memory. For [shared dev](dev.md), use
`dev csk-hub-dev`, `dev postgres-dev` or `dev storage-dev`. Hub dev redeploys from the `dev` branch. Postgres and Garage dev reuse their saved
standalone Compose files. For production and staging the CLI checks the active Git stack, main
reference and Compose paths. Blank, missing and undeclared variables preserve remote
settings. Remove obsolete settings manually after deployment. An unchanged plan skips
redeployment. Changes redeploy current main and can restart services. Apply checks the
plan again and verifies stored values. Concurrent changes after the check are possible.
After failure inspect Portainer and replan. Keep the local `.secrets/.csk-plan-key` private.

For emergencies only, append `--local` to both commands to deploy directly from
`.secrets/`. Reconcile, encrypt and commit afterward. New stacks require
[initial creation](setup.md#4-how-to-create-a-stack) before plan/apply.

## Retire Google Secret Manager manually

After a second maintainer and the recovery custodian verify decryption, compare all stacks,
verify staging and production deployments and check application health. Inventory remaining
consumers and retention obligations with the project owner. Once rollback no longer needs
the old bundles, remove obsolete grants and disable old versions. Verify again before
authorizing permanent deletion. Review unused billing resources separately. The CLI makes
no changes to Google Cloud.
