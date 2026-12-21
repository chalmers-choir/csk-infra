# Deployment policy

The app calls Propose deployment with its merged SHA, release URL, migration status
and complete GHCR digest set. The workflow runs only on main. One run per app can
deploy at a time. If a pending run is superseded, inspect main and retry the newest
eligible release. Every automatic request must match the public tag, VERSION,
release body and image allowlist. The script compares app migration and environment
files with both running pins so skipped releases cannot conceal changes.

## Enablement

Keep AUTO_PROMOTE_APPS unset during rollout. Configure it as a space-separated
repository variable, initially just csk-hub, after checking a candidate and a stable
release through staging. Add other applications only after verifying their runtime
contract. Allow Actions to create PRs. Protect main against direct pushes and require
up-to-date PRs without bypassing reviews or required checks. Bot-authored pushes
do not start ordinary push CI. The same run validates Compose and environment names,
checks the PR head before merging and verifies live services after each merge.
If repository rules require additional checks, use a scoped GitHub App for PRs
before enabling automatic merges. Never use admin override.

## Gates and exceptions

* Commit a root DEPLOYMENT_FREEZE file to stop new deployments. Cancel in-flight
  jobs before freezing. Remove it by reviewed PR to resume and retry the run.
* A migration or changed environment example stops automatic deployment. Review SQL,
  backups and compatibility with the previous app before a manual staging PR.
  Use expand/contract changes. Destructive migrations need a maintenance window and
  a tested recovery plan. Compose gates startup on successful migrate completion.
* Verify exact staged pins, database health, version, web marker where separate,
  homepage and any executable scripts/smoke/APP (arguments environment and version).
  A failed check stops promotion. Fix forward or restore known-good pins and recheck.
* A candidate ends at staging. A stable version cannot overwrite newer staging or
  production. For an urgent stable hotfix while staging is ahead, use the isolated
  verification procedure in [emergency](emergency.md). Never use a newer staging
  version as evidence for the hotfix.
* If production fails, freeze, inspect Portainer logs and verify schema compatibility
  before reverting. A rollback changes pins through Git, never a tag. Run the
  production check again and record the outcome on the deployment PR.
