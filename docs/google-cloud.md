# Set up Google Secret Manager for CSK

Use this once to share stack variables via Google Workspace identities. The end result
is one Google Cloud project with two secrets, `csk-staging` and `csk-production`.
Each version holds every stack's variables for that environment. Granting read access
includes database credentials and older accessible versions. Keep your individual
Portainer API key separate.

For deployment from local files alone, skip Google and use
[the CLI with --local](secrets-cli.md#deploy-to-portainer).

## 1. Choose who has access

Ask your Workspace administrator to check the webmaster address under **Directory →
Groups** and **Directory → Users** in the [Admin console](https://admin.google.com/).

- If it's a Google Group, review its members, owners and who can join or add members.
  Use it only if everyone with access should see the whole environment.
- If it's a shared login, alias or delegated mailbox, leave mail delivery alone and
  create a separate restricted Google Group for infrastructure access. Mail delegation
  doesn't grant Cloud IAM permissions. A shared login makes activity hard to attribute.
- Use individual accounts with two-step verification. Restrict membership changes to
  trusted owners. Consider separate staging, production and publisher groups. Keep two
  current maintainers able to recover group administration.

Group addresses below are placeholders. Never put real credentials in this public repo,
issue comments, screenshots or command arguments.

## 2. Create a project and link billing

1. Have an organization administrator open [Manage resources](https://console.cloud.google.com/cloud-resource-manager),
   select the choir's organization and create a dedicated project. Record its globally
   unique **project ID**. Use the ID in commands, not the display name.
2. Open [Billing](https://console.cloud.google.com/billing). Ask the choir's billing
   administrator to link an existing organization-controlled billing account or create
   one with approved payment details. Under **Billing → My projects**, check the
   project is linked to the intended account. See [linking permissions](https://cloud.google.com/billing/docs/how-to/modify-project).
3. Under **Billing → Budgets & alerts**, create a small monthly budget scoped to this
   project. Confirm that current maintainers receive alerts. [Budget alerts do not cap spending](https://cloud.google.com/billing/docs/how-to/budgets).

Workspace sign-in alone doesn't cover Cloud usage. The [Free Tier](https://cloud.google.com/free/docs/free-cloud-features)
requires active billing. The [Secret Manager allowance](https://cloud.google.com/secret-manager/pricing)
is shared by billing account. With automatic replication, two retained versions per
environment normally use four of six free active versions. Disabled versions count.
Other projects, extra versions and reads beyond the allowance can generate charges.
Check billing reports after rollout and at handover.

## 3. Enable the API and create empty secrets

Install [Google Cloud CLI](https://cloud.google.com/sdk/docs/install) and Python 3.9+.
Run the following in a terminal as the setup administrator. The administrator needs
permission to enable APIs, create secrets and set their IAM policies. For example,
Service Usage Admin and Secret Manager Admin on this dedicated project cover these
operations. Regular maintainers don't need those roles.

```sh
gcloud auth login
gcloud auth list --filter=status:ACTIVE
export GOOGLE_CLOUD_PROJECT='replace-with-project-id'
gcloud projects describe "$GOOGLE_CLOUD_PROJECT" --format='value(projectId)'
gcloud services enable secretmanager.googleapis.com --project="$GOOGLE_CLOUD_PROJECT"
gcloud secrets create csk-staging --replication-policy=automatic --project="$GOOGLE_CLOUD_PROJECT"
gcloud secrets create csk-production --replication-policy=automatic --project="$GOOGLE_CLOUD_PROJECT"
```

Check the active identity and project before enabling services. If a secret already
exists, inspect its owner, replication policy and version history in
[Secret Manager](https://console.cloud.google.com/security/secret-manager) before
using it. Do not delete and recreate it. Pre-creating empty secrets lets publishers
work without project-wide creation rights.

## 4. Grant access on each secret

Use [secret-level IAM roles](https://cloud.google.com/iam/docs/roles-permissions/secretmanager).
The following example grants staging readers access and lets staging publishers review
and add versions. Publishers need all three roles even if the two groups don't overlap.

```sh
SECRET=csk-staging
READERS='staging-readers@example.org'
PUBLISHERS='staging-publishers@example.org'

gcloud secrets add-iam-policy-binding "$SECRET" --project="$GOOGLE_CLOUD_PROJECT" \
  --member="group:$READERS" --role=roles/secretmanager.secretAccessor

for role in secretAccessor viewer secretVersionAdder; do
  gcloud secrets add-iam-policy-binding "$SECRET" --project="$GOOGLE_CLOUD_PROJECT" \
    --member="group:$PUBLISHERS" --role="roles/secretmanager.$role"
done

gcloud secrets get-iam-policy "$SECRET" --project="$GOOGLE_CLOUD_PROJECT"
```

Repeat with `SECRET=csk-production` and explicitly chosen production groups. Check
project and organization IAM for inherited access too. For an individual principal use
`user:` in place of `group:`. A group itself never signs in.

Only maintainers authorized to **permanently destroy versions** should use
`--prune`. Give that smaller group Secret Version Manager on the relevant secret
in addition to read and viewer access. It includes adding versions.

```sh
CUSTODIANS='version-custodians@example.org'
gcloud secrets add-iam-policy-binding "$SECRET" --project="$GOOGLE_CLOUD_PROJECT" \
  --member="group:$CUSTODIANS" --role=roles/secretmanager.secretVersionManager
```

## 5. Publish staging and verify access

Each maintainer runs `gcloud auth login` as themselves and exports the project ID
in their shell. The CLI uses the active gcloud account. No service account key or
application-default login is required.

1. From the repo root, have a publisher verify all seven staging files in `.secrets/`
   against the running deployment or trusted password manager. Newly generated
   passwords may differ from those in use. Don't publish from an out-of-date checkout.
2. Run `scripts/csk google plan staging`. Review the project, stacks, key names,
   skipped blanks and retained count. The first plan should publish one version.
3. Run `scripts/csk google apply staging --approve DIGEST` with the reviewed digest.
   This publishes the bundle without deploying anything. Repeat the plan and check
   that `publish` is false.
4. Have a reader configure [Portainer access](secrets-cli.md#deploy-to-portainer)
   and run `scripts/csk portainer plan staging csk-hub-staging`. Check the Google
   source version and proposed differences. This reads the bundle in memory and
   leaves the stack unchanged. Avoid printing the bundle with gcloud.
5. Repeat for production using verified production files and the production groups.
   Review [retention and deployment](secrets-cli.md) before rotating or deploying.

## Troubleshooting and handover

- **403** — Check the active account, project ID, API status and group membership.
  IAM updates can take time. A reader can run Portainer plans but needs additional
  metadata permissions for Google publication plans. Check Portainer token permissions
  separately if the failing host is Portainer.
- **404 or no latest version** — Verify the project and environment. An empty secret
  needs its first publication before a reader can deploy.
- **Plan changed** — Re-run plan from the same checkout. Coordinate with other
  publishers. Never paste the contents of a failing secret into a support request.
- **Annual handover** — Test new maintainers' access first. Transfer group ownership,
  billing administration and alert delivery. Remove outgoing members and direct grants,
  revoke their Portainer tokens and [rotate credentials](credentials.md) they could
  have copied. Removing access cannot recall downloaded values.
