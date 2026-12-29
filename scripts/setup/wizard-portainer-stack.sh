#!/usr/bin/env bash
#
# Creates a stack in Portainer (docs/setup.md), or sets up shared dev (docs/dev.md).
#
#   scripts/setup/wizard-portainer-stack.sh                a stack for production or staging
#   scripts/setup/wizard-portainer-stack.sh --dev-secrets  create and encrypt dev's settings
#   scripts/setup/wizard-portainer-stack.sh --dev [app …]  create dev's stacks

set -euo pipefail

# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
ENV_FILE="$ROOT/.env"
TOTAL_STAGES=4
repository=https://github.com/chalmers-choir/csk-infra
branch=refs/heads/main

case "${1:-}" in
  --dev-secrets)
    scripts/secrets/generate-secrets.py --dev
    if [[ -t 0 ]] && confirm "Register or review the four app clients in dev Hub now?"; then
      DEV_SECRETS_WIZARD=1 scripts/setup/wizard-hub-clients.sh --dev
    fi
    step "Review .secrets/*-dev.env locally. Empty SMTP values are fine. Provisioning can detect TRUSTED_PROXIES."
    read -r -p "Type yes to encrypt dev files with SOPS: " answer
    [[ "$answer" == yes ]] || exit 0
    scripts/csk secrets encrypt dev
    files=(secrets/dev/{postgres,storage,csk-hub,csk-bookie,klokkylen,utantill,chalmers-sangkor}.enc.env)
    git add -- "${files[@]}"
    python3 scripts/secrets/check-secrets.py
    git diff --cached --stat -- "${files[@]}"
    git diff --cached --quiet -- "${files[@]}" && exit 0
    read -r -p "Type yes to commit only the seven encrypted dev files: " answer
    [[ "$answer" == yes ]] || exit 0
    git commit --only -m "Configure encrypted shared dev credentials" -- "${files[@]}"
    exit 0 ;;
  --dev) TOTAL_STAGES=1 ;;
  "") ;;
  *) echo "Usage: $0 [--dev-secrets|--dev [app ...]]" >&2; exit 2 ;;
esac

banner "Create a Portainer stack"

stage "Connect and choose a stack"
PORTAINER_URL="$(_existing PORTAINER_URL || true)"
PORTAINER_API_KEY="$(_existing PORTAINER_API_KEY || true)"
if [[ -z "$PORTAINER_URL" ]]; then
  ask PORTAINER_URL "Portainer HTTPS URL:"
  write_env PORTAINER_URL "$PORTAINER_URL"
fi
if [[ -z "$PORTAINER_API_KEY" ]]; then
  open_url "$PORTAINER_URL"
  step "In Portainer, open your account menu → Access tokens and create an API key."
  ask_secret PORTAINER_API_KEY "Paste the API key:"
  write_env PORTAINER_API_KEY "$PORTAINER_API_KEY"
  chmod 600 "$ENV_FILE"
fi
export PORTAINER_URL PORTAINER_API_KEY
chmod 600 "$ENV_FILE"
if [[ ${1:-} == --dev ]]; then
  shift
  exec python3 scripts/dev/provision-dev.py "$@"
fi
python3 scripts/setup/portainer.py check
step "Read the current main revision from GitHub."
main_ref=$(git ls-remote --exit-code "$repository" "$branch")
revision=${main_ref%%$'\t'*}
git cat-file -e "$revision^{commit}" 2>/dev/null || { warn "Fetch main and rerun to load $revision."; exit 1; }
select environment in production staging; do
  [[ -n "${environment:-}" ]] && break
  warn "Choose 1 or 2."
done
stack_rows="$(python3 scripts/setup/portainer.py stacks "$environment" "$revision")"
if [[ -z "$stack_rows" ]]; then
  warn "Could not load the repository's stack list. Check Python and scripts/csk."
  exit 1
fi
stack_names=()
while IFS= read -r stack_name; do stack_names+=("$stack_name"); done <<< "$stack_rows"
step "Choose a stack from the repository's declared stack list."
select stack in "${stack_names[@]}"; do
  [[ -n "${stack:-}" ]] && break
  warn "Choose one of the listed stacks."
done
if python3 scripts/setup/portainer.py missing "$stack"; then
  say "No stack named $stack exists in Portainer."
else
  say "Use scripts/csk portainer plan to update an existing stack."
  exit 1
fi

stage "Select the SOPS identity"
AGE_KEY_FILE="${SOPS_AGE_KEY_FILE:-$(_existing SOPS_AGE_KEY_FILE || true)}"
AGE_KEY_FILE="${AGE_KEY_FILE#\"}"
AGE_KEY_FILE="${AGE_KEY_FILE%\"}"
if [[ -z "$AGE_KEY_FILE" ]]; then
  age_key_candidates=()
  for candidate in "$HOME/.config/sops/age/keys.txt" "$HOME/Library/Application Support/sops/age/keys.txt"; do
    [[ -f "$candidate" ]] && age_key_candidates+=("$candidate")
  done
  if (( "${#age_key_candidates[@]}" == 1 )); then
    AGE_KEY_FILE="${age_key_candidates[0]}"
  elif (( "${#age_key_candidates[@]}" > 1 )); then
    step "Choose which age identity should decrypt this stack."
    select AGE_KEY_FILE in "${age_key_candidates[@]}"; do
      [[ -n "${AGE_KEY_FILE:-}" ]] && break
      warn "Choose one of the listed identity files."
    done
  else
    ask SOPS_AGE_KEY_FILE "Path to your age identity file:"
    AGE_KEY_FILE="$SOPS_AGE_KEY_FILE"
  fi
fi
if [[ ! -f "$AGE_KEY_FILE" ]]; then
  warn "Age identity file not found: $AGE_KEY_FILE"
  say "Follow docs/secrets-cli.md → Set up access. The public age key must be added to the repo's SOPS recipients before it can decrypt these files."
  exit 1
fi
SOPS_AGE_KEY_FILE="$AGE_KEY_FILE"
write_env SOPS_AGE_KEY_FILE "\"$SOPS_AGE_KEY_FILE\""
export SOPS_AGE_KEY_FILE="$AGE_KEY_FILE"
note "For apps with Hub sign-in, create the client in the matching Hub, then encrypt and merge its credentials to main before deploying."
pause "Ready to choose an endpoint?"

app=$stack
if [[ "$environment" == staging ]]; then app=${stack%-staging}; fi
host=""
case "$app" in
  postgres) ;;
  storage) host=s3.chalmerssangkor.se
    if [[ "$environment" == staging ]]; then host="staging-$host"; fi ;;
  observability) host=grafana.chalmerssangkor.se ;;
  mailpit) host=mailpit.chalmerssangkor.se ;;
  drizzle-gateway) host=db.chalmerssangkor.se
    if [[ "$environment" == staging ]]; then host="staging-$host"; fi ;;
  *) host=$(scripts/release/check-deployment.py "$environment" "$app" --print-host) ;;
esac

stage "Choose the endpoint, review and deploy"
endpoint_rows="$(python3 scripts/setup/portainer.py endpoints)"
[[ -n "$endpoint_rows" ]] || { warn "Portainer returned no Docker endpoints."; exit 1; }
endpoint_ids=()
endpoint_labels=()
while IFS=$'\t' read -r endpoint_id endpoint_name endpoint_url; do
  endpoint_ids+=("$endpoint_id")
  endpoint_labels+=("$endpoint_name · $endpoint_url (ID $endpoint_id)")
done <<< "$endpoint_rows"
step "Choose the endpoint where this stack will run."
select endpoint_label in "${endpoint_labels[@]}"; do
  [[ -n "${endpoint_label:-}" ]] && break
  warn "Choose one of the listed endpoints."
done
endpoint_id="${endpoint_ids[$((REPLY - 1))]}"
result=0
python3 scripts/setup/portainer.py create "$environment" "$stack" "$endpoint_id" "$repository" "$branch" "$revision" "$host" || result=$?

if [[ "$result" == 10 ]]; then exit 0; fi
if [[ "$result" != 0 ]]; then exit "$result"; fi

stage "Verify $stack after creation"
say "Portainer has created $stack. Check its containers in Stacks → $stack."
if [[ "$app" == postgres ]]; then
  step "No public DNS record is needed. Follow docs/setup.md §5 to check database setup."
  exit 0
fi
if [[ "$host" == chalmerssangkor.se ]]; then
  warn "Keep the existing site live until the content and media have been imported and verified."
  step "Only at the approved cutover, ask the zone administrator to point the apex A record to 129.16.159.15."
else
  step "Ask the chalmerssangkor.se administrator to add or verify this DNS record:"
  say "$host → CNAME portainer.chs.se. (or A 129.16.159.15)"
fi
if [[ "$app" == storage ]]; then
  step "Follow docs/setup.md §6 and docs/storage.md to check Garage and the buckets."
  exit 0
fi
if [[ "$app" == observability ]]; then
  step "Follow docs/observability.md → Set it up to check the logs."
  exit 0
fi
if [[ "$app" == mailpit ]]; then
  step "Follow docs/mailpit.md → Set it up to check it."
  exit 0
fi
if [[ "$app" == drizzle-gateway ]]; then
  step "Follow docs/database-browser.md to verify access, then stop the stack."
  exit 0
fi
step "Check that migrate exited with code 0 and the app started."
say "After DNS and TLS are ready, check the release and front page (up to 20 minutes)."
note "To run later from updated main: scripts/release/check-deployment.py $environment $app"
confirm "Check https://$host now?" || exit 0
pins="$environment/$app/compose.yml"
if ! git show "$revision:$pins" | cmp -s - "$pins"; then
  warn "Local pins differ from the deployed revision. Check from a checkout of $revision."
  exit 1
fi
scripts/release/check-deployment.py "$environment" "$app"
step "Open the app and verify sign-in. For a new Hub, bootstrap the admin first (docs/setup.md §7)."
open_url "https://$host"
