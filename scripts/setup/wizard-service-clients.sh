#!/usr/bin/env bash
# Prepare the other apps' independent, initially grantless service credentials.
set +x
set -euo pipefail
# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"
root="$(cd "$(dirname "$0")/../.." && pwd)"
case "${1:-}" in
  --production) tier=production; suffix=; prefix= ;;
  --staging) tier=staging; suffix=-staging; prefix=staging- ;;
  --dev) tier=dev; suffix=-dev; prefix=dev- ;;
  *) echo "Usage: $0 --production|--staging|--dev" >&2; exit 2 ;;
esac
[[ "$#" = 1 ]] || exit 2
helper="$root/scripts/setup/service-clients.py"
apps=(csk-hub klokkylen utantill chalmers-sangkor)
TOTAL_STAGES=2
banner "Portfolio service clients ($tier)"
say "Restore all settings for this environment first: scripts/csk secrets decrypt $tier."
if [[ "$tier" == dev ]]; then
  stage "Prepare reproducible DEV credentials"
  say "The new Hub DEV seed registers the clients without grants."
  status=$(python3 "$helper" sync-dev "$root/.secrets" dev)
  say "$status. Existing matching credentials are kept."
else
  stage "Register independent Service Clients"
  open_url "https://${prefix}portal.chalmerssangkor.se/admin/oidc-clients"
  for app in "${apps[@]}"; do
    status=$(python3 "$helper" check "$root/.secrets" "$tier" "$app")
    if [[ "$status" == configured ]]; then
      say "$app already configured; keeping credentials."
      continue
    fi
    step "Find or create a distinct Service Client for $app in this Hub. Do not enable sign-in or add scopes."
    note "There is no new API resource or grant to create here. Reuse the app's existing resource."
    id=; secret=
    ask_secret id "Client ID:"
    ask_secret secret "Client secret:"
    printf '%s\n%s\n' "$id" "$secret" | python3 "$helper" update "$root/.secrets" "$tier" "$app"
    unset id secret
  done
fi
stage "Review and encrypt"
for app in "${apps[@]}"; do
  step "scripts/csk secrets diff $tier $app$suffix"
  step "scripts/csk secrets encrypt $tier $app$suffix"
done
note "Merge only encrypted settings, then review and apply the four stack plans. DEV needs the updated Hub seed and a reset."
note "No live configuration, registration or deployment is performed by the wizard itself."
finish
