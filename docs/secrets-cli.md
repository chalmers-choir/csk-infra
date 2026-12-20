# Review and apply stack variables

For first-time setup, see [Google Cloud and Workspace access](google-cloud.md).

Run `scripts/csk` with Python 3.9+ from this checkout. No Python packages are needed.
The two independent workflows are:

- `google` merges the seven local `.secrets/*.env` files for one environment into a
  JSON object keyed by exact stack name in Secret Manager (`csk-staging` or `csk-production`).
- `portainer` reads one stack from the latest Google version in memory and updates its
  Portainer environment. Use `--local` on both commands to deploy directly from one local
  file without Google Cloud or gcloud.

Plan prints JSON with key names, actions and an approval digest. It makes no remote writes.
The first plan creates a private random key at `.secrets/.csk-plan-key` in the gitignored
directory. Keep this file private. Apply repeats the reads and checks the digest on the same
checkout before any write. Use the same arguments and replace DIGEST with the reviewed value.
The digest detects drift. It does not authenticate a separate reviewer or grant access.

## Publish to Google

Use a dedicated Google Cloud project with active billing and the Secret Manager API enabled.
Use Google groups to grant access separately to each environment. Anyone who can read a
bundle can read every stack in that environment. Sign in as yourself with the Google Cloud CLI.
The active account needs secret get, version list and access to plan, plus addVersion to
publish, create on the project for initial creation, and version destroy only for pruning.
An administrator can pre-create the empty secrets with automatic replication instead.
For Portainer deployment from Google, grant only Secret Manager Secret Accessor
(`roles/secretmanager.secretAccessor`) on the relevant secret. The CLI reads
`versions/latest:access` in memory. A Google Group can hold this role for individual
members. A shared mailbox or alias does not grant its readers IAM permissions.
Use individual sign-ins with MFA and restrict who can add group members.

Check your local values first. The generator can create fresh passwords that do not match
running databases. Plans redact values and cannot verify that credentials work.

```sh
gcloud auth login
export GOOGLE_CLOUD_PROJECT=your-project-id
scripts/csk google plan staging
scripts/csk google apply staging --approve DIGEST
```

Use production in place of staging for production. You can also supply `--project ID`.
For later rotations, review the version numbers in **destroy** before approving:

```sh
scripts/csk google plan staging --prune
scripts/csk google apply staging --prune --approve DIGEST
```

Without pruning the CLI refuses to publish a fourth retained version in a bundle.
Pruning permanently destroys all but the two newest retained versions, including disabled
versions in the count. It can run even if no values changed. A new version is read back
before cleanup. Delayed destruction policies require manual cleanup. To restore older
values, recover them into the local files and review a new publication.

The [free allowance](https://cloud.google.com/secret-manager/pricing) is shared across the
billing account. Two versions per environment leave room for a new version during rotation
with automatic replication. A temporary fourth version, other projects or replicas can incur
charges. This tool cannot enforce an account spending cap.

## Deploy to Portainer

Keep your personal Portainer token in a password manager. For each terminal session,
run these commands from the repo root in Bash or zsh. Replace the example origin with
the trusted HTTPS address you use to sign in, without a path or `/api`. Paste the
token at the hidden prompt and press Enter. The CLI reads `PORTAINER_API_KEY` from
the shell environment. Keep it out of stack files, `.secrets/`, shell history and Git.

```sh
export PORTAINER_URL='https://portainer.example.org'
PORTAINER_API_KEY="$(python3 -c 'from getpass import getpass; print(getpass("Portainer API token: "))')"
export PORTAINER_API_KEY
```

Run `unset PORTAINER_API_KEY` when finished.

The token needs stack list and inspect access for plan and Git redeploy permission for apply.

```sh
scripts/csk portainer plan staging csk-hub-staging
scripts/csk portainer apply staging csk-hub-staging --approve DIGEST

# Direct local workflow, independent of Google
scripts/csk portainer plan production csk-hub --local
scripts/csk portainer apply production csk-hub --local --approve DIGEST
```

Only active Git Compose stacks matching [setup](setup.md) are accepted. A changed
environment triggers a Git redeploy of **current main**. This can restart services and
pick up newer commits. The approval does not pin the Git revision. The CLI verifies stored
variables, not container health. Check the deployment afterwards. Updating a variable
does not rotate credentials in an existing database or external service.

## Merge rules and recovery

- Use literal NAME=value lines, full-line comments and optional simple matching quotes.
  No shell evaluation, inline comments, multiline or escaped quoted values.
- Missing and empty assignments preserve remote values. Deletion and intentional clearing
  require separate manual review. Undeclared local keys fail validation. Obsolete keys in
  Google are ignored during deployment. Only nonempty declared values are deployed.
- Google publication uses all local files for the environment. A stale local copy can
  overwrite other maintainers' updates. Inspect the changed key names carefully.
- One operator at a time. Remote reads and writes are not atomic. A race after the final
  read is possible. On partial failure or timeout inspect remote state and run plan again.
  Secret creation, publication, cleanup and redeploy are separate operations.
- Run `python3 scripts/test_csk.py` for offline tests using synthetic credentials.
