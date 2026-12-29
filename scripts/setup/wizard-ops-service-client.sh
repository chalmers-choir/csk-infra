#!/usr/bin/env bash
# Set up or extend a dedicated Ops diagnostics service client for one target environment.
set +x # Never trace credentials, even when invoked with bash -x.
set -euo pipefail
# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"
root="$(cd "$(dirname "$0")/../.." && pwd)"
case "${1:-}" in
  --staging) target=staging; prefix=staging-; environment=staging; stack=csk-ops-staging ;;
  --dev) target=development; prefix=dev-; environment=staging; stack=csk-ops-staging ;;
  --production) target=production; prefix=; environment=production; stack=csk-ops ;;
  *) echo "Usage: $0 --staging|--dev|--production" >&2; exit 2 ;;
esac
[[ "$#" = 1 ]] || { echo "Choose exactly one target." >&2; exit 2; }
ENV_FILE="$root/.secrets/$stack.env"
helper="$root/scripts/setup/ops-service-client.py"
if [[ ! -f "$ENV_FILE" ]]; then
  warn "Restore $environment settings first: scripts/csk secrets decrypt $environment"
  warn "For initial setup only, generate missing settings as documented in docs/environment.md."
  exit 1
fi
if [[ "$target" == development ]]; then
  HUB_ENV="$root/.secrets/csk-hub-dev.env"
  if [[ ! -f "$HUB_ENV" ]]; then
    warn "Restore DEV Hub settings first: scripts/csk secrets decrypt dev csk-hub-dev"
    exit 1
  fi
  TOTAL_STAGES=2
  banner "Ops diagnostics service client (development, local files only)"
  stage "Prepare reproducible DEV credentials"
  say "No browser registration. The Hub DEV seed creates all five API resources and one service-only client."
  say "Generate a new pair only if neither restored file already has one; never rotate a matching pair."
  status=$(python3 "$helper" sync-dev "$ENV_FILE" development --hub-file "$HUB_ENV")
  if [[ "$status" == unchanged ]]; then
    say "The two DEV credentials already match. No local settings changed."
  else
    say "Saved DEMO_OPS_SERVICE_CLIENT in $HUB_ENV and the development entry of DIAGNOSTICS_CLIENTS in $ENV_FILE."
  fi
  note "The seed reuses the exact Website API resource https://dev.chalmerssangkor.se: adds diagnostics beside api:website.revalidate and preserves the Bookie grant. Do not create a duplicate manually."
  stage "Review and encrypt both settings"
  step "scripts/csk secrets diff dev csk-hub-dev"
  step "scripts/csk secrets diff staging csk-ops-staging"
  step "scripts/csk secrets encrypt dev csk-hub-dev"
  step "scripts/csk secrets encrypt staging csk-ops-staging"
  step "Review and merge the two encrypted settings changes together."
  step "Deploy a Hub build with service-client seeding to DEV, so the DEV branch gets the new Compose overlay."
  step "After pulling main, plan the DEV Hub and staging Ops stacks separately:"
  step "scripts/csk portainer plan dev csk-hub-dev"
  step "scripts/csk portainer plan staging csk-ops-staging"
  step "Review each plan before applying its own digest (docs/environment.md)."
  note "An existing DB needs a deliberate DEV reset for the seed to run, unless the same manual client already works. A reset deletes DEV Hub data and files. Follow docs/dev.md."
  note "The wizard does not deploy, reset data or create a live client."
  finish
  exit 0
fi
status=$(python3 "$helper" check "$ENV_FILE" "$target")
TOTAL_STAGES=2
banner "Ops diagnostics service client ($target)"
stage "Register the target API resources and service client"
admin_url="https://${prefix}portal.chalmerssangkor.se/admin/oidc-clients"
website_origin="https://chalmerssangkor.se"
if [[ -n "$prefix" ]]; then
  website_origin="https://${prefix%-}.chalmerssangkor.se"
fi
say "In target Hub Admin → Clients ($admin_url):"
step "For each deployed diagnostics receiver, register or verify its API resource and read-only scope:"
say "  Hub API: https://${prefix}portal.chalmerssangkor.se — api:csk-hub.diagnostics.read"
say "  Bookie API: https://${prefix}bookie.chalmerssangkor.se — api:csk-bookie.diagnostics.read"
say "  Klokkylen API: https://${prefix}klokkylen.chalmerssangkor.se — api:klokkylen.diagnostics.read"
say "  Utantill API: https://${prefix}utantill.chalmerssangkor.se — api:utantill.diagnostics.read"
say "  Website API: $website_origin — api:chalmers-sangkor.diagnostics.read"
note "If a resource already exists, add its diagnostics scope without removing other scopes."
note "Website API: find the existing exact resource $website_origin first (Bookie uses api:website.revalidate)."
step "Edit that resource to add api:chalmers-sangkor.diagnostics.read alongside its existing scopes; do not create a duplicate or remove the Bookie grant."
step "Grant the applicable diagnostics scopes to one dedicated service-only Ops client in this Hub."
step "Keep user sign-in, redirects, delegation and write permissions off."
open_url "$admin_url"
replace=()
if [[ "$status" == configured ]]; then
  note "$target already has credentials in $ENV_FILE. Adding scopes does not require a new client or secret."
  step "Edit the existing Ops service client and save the additional machine scopes, keeping its existing grants."
  if ! confirm "Replace this target's credentials instead (for rotation or a lost/reset client)?"; then
    pause "Press Enter when the existing client's grants are saved"
    stage "Verify the additional grants"
    say "No local settings changed. Keep the existing client credentials and let any cached tokens expire."
    say "Test the deployed receivers in Ops as a GitHub operator."
    exit 0
  fi
  replace=(--replace)
fi
step "Create a dedicated service-only Ops client and grant the applicable diagnostics scopes."
step "Copy the client ID and secret shown once by Hub."
id=
secret=
ask_secret id "Client ID:"
ask_secret secret "Client secret:"
printf '%s\n%s\n' "$id" "$secret" | python3 "$helper" update "$ENV_FILE" "$target" "${replace[@]}"
unset id secret
say "Saved only DIAGNOSTICS_CLIENTS in $ENV_FILE."
stage "Review, encrypt and deploy later"
step "scripts/csk secrets diff $environment $stack"
step "scripts/csk secrets encrypt $environment $stack"
step "Review and merge only the intended encrypted settings change."
step "After pulling main, scripts/csk portainer plan $environment $stack"
step "Review the plan, then apply with its digest per docs/environment.md."
note "The wizard configures no live service. Verify the receivers and Ops deployment before testing; revoke the replaced client after successful verification."
WRITTEN_ENV+=(DIAGNOSTICS_CLIENTS)
finish
