#!/usr/bin/env bash
# Register a dedicated Klokkylen diagnostics service client, then save its credentials locally.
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
status=$(python3 "$helper" check "$ENV_FILE" "$target")
TOTAL_STAGES=2
banner "Ops diagnostics service client ($target)"
stage "Register the target service client"
admin_url="https://${prefix}portal.chalmerssangkor.se/admin/oidc-clients"
resource="https://${prefix}klokkylen.chalmerssangkor.se"
say "In target Hub Admin → Clients ($admin_url):"
step "Register or verify API resource $resource, scope api:klokkylen.diagnostics.read."
step "Create a dedicated service-only Ops client: no user sign-in, no redirects, no delegated or write permissions."
step "Grant only api:klokkylen.diagnostics.read on that resource."
replace=()
if [[ "$status" == configured ]]; then
  note "$target already has credentials in $ENV_FILE. Inspect the existing client in Hub; its secret isn't displayed."
  confirm "Register a replacement and overwrite only this target?" || { say "Nothing changed."; exit 0; }
  replace=(--replace)
fi
open_url "$admin_url"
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
note "The wizard configures no live service. Verify the receiver and Ops deployment before testing; revoke the replaced client after successful verification."
WRITTEN_ENV+=(DIAGNOSTICS_CLIENTS)
finish
