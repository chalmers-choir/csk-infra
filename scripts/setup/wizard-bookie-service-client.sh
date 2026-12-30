#!/usr/bin/env bash
# Prepare Bookie's independent machine credentials, without changing any live service.
set +x
set -euo pipefail
# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"
root="$(cd "$(dirname "$0")/../.." && pwd)"
case "${1:-}" in
  --production) tier=production; suffix=; prefix=; website=https://chalmerssangkor.se ;;
  --staging) tier=staging; suffix=-staging; prefix=staging-; website=https://staging.chalmerssangkor.se ;;
  --dev) tier=dev; suffix=-dev; prefix=dev-; website=https://dev.chalmerssangkor.se ;;
  *) echo "Usage: $0 --production|--staging|--dev" >&2; exit 2 ;;
esac
[[ "$#" = 1 ]] || exit 2
stack="csk-bookie$suffix"
ENV_FILE="$root/.secrets/$stack.env"
helper="$root/scripts/setup/bookie-service-client.py"
if [[ ! -f "$ENV_FILE" ]]; then
  warn "Restore Bookie settings first: scripts/csk secrets decrypt $tier $stack"
  exit 1
fi
TOTAL_STAGES=2
banner "Bookie service client ($tier)"
if [[ "$tier" == dev ]]; then
  HUB_ENV="$root/.secrets/csk-hub-dev.env"
  if [[ ! -f "$HUB_ENV" ]]; then
    warn "Restore DEV Hub settings first: scripts/csk secrets decrypt dev csk-hub-dev"
    exit 1
  fi
  stage "Prepare reproducible DEV credentials"
  say "No browser registration. The updated Hub DEV seed creates the separate service client."
  status=$(python3 "$helper" sync-dev "$ENV_FILE" dev --hub-file "$HUB_ENV")
  if [[ "$status" == unchanged ]]; then
    say "The credentials already match. No local settings changed."
  else
    say "Saved the dedicated pair in Bookie and the matching DEMO_BOOKIE_SERVICE_CLIENT in Hub."
  fi
else
  status=$(python3 "$helper" check "$ENV_FILE" "$tier")
  stage "Register the dedicated service client"
  admin="https://${prefix}portal.chalmerssangkor.se/admin/oidc-clients"
  step "Verify or register the Website API resource $website with scope api:website.revalidate."
  note "Preserve any diagnostics scopes. Do not create a duplicate resource."
  step "Create a service-only Bookie website refresh client: no sign-in, redirects, login claims or delegated scopes."
  step "Grant only api:website.revalidate on the existing Website API resource."
  note "Keep the organizer login credentials and user permissions. Its machine grants must be unticked."
  replace=()
  if [[ "$status" == configured ]]; then
    if ! confirm "Replace the configured service pair?"; then exit 0; fi
    replace=(--replace)
  fi
  open_url "$admin"
  say "Copy the client ID and secret shown once by Hub."
  id=; secret=
  ask_secret id "Client ID:"
  ask_secret secret "Client secret:"
  printf '%s\n%s\n' "$id" "$secret" | python3 "$helper" update "$ENV_FILE" "$tier" "${replace[@]}"
  unset id secret
fi
stage "Review and encrypt"
step "scripts/csk secrets diff $tier $stack"
step "scripts/csk secrets encrypt $tier $stack"
if [[ "$tier" == dev ]]; then
  step "scripts/csk secrets diff dev csk-hub-dev"
  step "scripts/csk secrets encrypt dev csk-hub-dev"
  note "Review and merge both encrypted files together. Reset DEV Hub with the split-client seed; the reset deletes DEV data."
fi
note "Follow docs/credentials.md#bookie-website-refresh for setup, plan/apply and verification."
note "No live change or deployment has been made by the wizard."
finish
