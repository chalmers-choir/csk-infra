#!/usr/bin/env bash
#
# Walks you through registering each app's Hub sign-in (OIDC) client and writes its issuer, client
# ID and secret into the app's .secrets file, ready for encryption (docs/credentials.md).
#
#   scripts/setup/wizard-hub-clients.sh            production Hub, .secrets/<app>.env
#   scripts/setup/wizard-hub-clients.sh --staging  staging Hub, .secrets/<app>-staging.env
#   scripts/setup/wizard-hub-clients.sh --staging csk-ops   only the named apps
#
# Apps that already have a client are skipped. Name an app to check its client or replace it.
#
# Recover existing files or generate new ones first: this reads each app's PUBLIC_HOST from its file.

set -euo pipefail

# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"

root="$(cd "$(dirname "$0")/../.." && pwd)"
out="$root/.secrets"
environment=production
case "${1:-}" in
  "") ;;
  --staging | --dev) environment="${1#--}"; shift ;;
  -*) echo "Usage: $0 [--staging|--dev] [app...]" >&2; exit 2 ;;
esac
named=" $* "
suffix=""
[ "$environment" = production ] || suffix="-$environment"
env_file() { printf '%s/%s%s.env' "$out" "$1" "$suffix"; }
value() { [ -f "$1" ] && sed -n "s/^$2=//p" "$1" | tail -n 1 || true; }

stacks="csk-hub utantill klokkylen csk-bookie chalmers-sangkor"
# CSK Ops shows dev too, but isn't there.
[ "$environment" = dev ] || stacks="$stacks csk-ops"
# One Grafana and one Mailpit serve the other environments too. They sign in with production Hub.
[ "$environment" != production ] || stacks="$stacks observability mailpit"
for stack in "$@"; do
  [[ "$stack" != csk-hub && " $stacks " == *" $stack "* ]] || {
    echo "${RED}✖${RESET} $stack has no Hub client in $environment. Choose from: ${stacks#csk-hub }" >&2
    exit 2
  }
done
for stack in $stacks; do
  [ -f "$(env_file "$stack")" ] || {
    echo "${RED}✖${RESET} $(env_file "$stack") is missing. Run scripts/secrets/generate-secrets.py${suffix:+ --$environment} first." >&2
    exit 1
  }
done

hub_host="$(value "$(env_file csk-hub)" PUBLIC_HOST)"
issuer="https://$hub_host/api/auth"
admin_url="https://$hub_host/admin/oidc-clients"
if [[ "$environment" == dev && "$hub_host" != dev-portal.chalmerssangkor.se ]]; then
  warn "Expected the dev Hub hostname."; exit 1
fi

# copy TEXT puts TEXT on the clipboard where there is one, so it can be pasted into Hub.
copy() {
  if command -v pbcopy >/dev/null 2>&1; then printf '%s' "$1" | pbcopy
  elif command -v wl-copy >/dev/null 2>&1; then printf '%s' "$1" | wl-copy
  elif command -v xclip >/dev/null 2>&1; then printf '%s' "$1" | xclip -selection clipboard
  elif command -v clip.exe >/dev/null 2>&1; then printf '%s' "$1" | clip.exe
  else return 0; fi
  note "(the callback is on your clipboard)"
}

# has_client STACK ISSUER_VAR ID_VAR SECRET_VAR: whether STACK's .secrets file has a client in this Hub.
has_client() {
  local file; file="$(env_file "$1")"
  [ "$(value "$file" "$2")" = "$issuer" ] && [ -n "$(value "$file" "$3")" ] && [ -n "$(value "$file" "$4")" ]
}

# choose takes the same arguments as client, and decides if the app gets a stage.
choose() {
  if [ "$named" != "  " ]; then
    [[ "$named" == *" $1 "* ]] || return 0
  elif has_client "$1" "$3" "$4" "$5"; then
    HAVE_CLIENT="${HAVE_CLIENT:+$HAVE_CLIENT, }$1"
    return 0
  fi
  CHOSEN="$CHOSEN$1 "
  TOTAL_STAGES=$((TOTAL_STAGES + 1))
}

# client STACK NAME ISSUER_VAR ID_VAR SECRET_VAR CALLBACK_PATH SCOPES CLAIM_GROUP [API_RESOURCE]
#
# One stage: shows what to enter in Hub's "Create client" form for STACK, then writes the issuer,
# client ID and secret into STACK's .secrets file. SCOPES are the form's checkbox labels besides
# sign-in; CLAIM_GROUP is the access-control checkbox, or -. API_RESOURCE is the one API resource to tick,
# for an app that calls another app.
client() {
  local stack="$1" name="$2" issuer_var="$3" id_var="$4" secret_var="$5" callback_path="$6" scopes="$7" claim_group="$8" api_resource="${9:-}"
  local host callback id secret
  [[ "$CHOSEN" == *" $stack "* ]] || return 0
  ENV_FILE="$(env_file "$stack")"
  host="$(value "$ENV_FILE" PUBLIC_HOST)"
  [ -n "$host" ] || host="$(value "$ENV_FILE" GRAFANA_HOST)"
  [ -n "$host" ] || host="$(value "$ENV_FILE" MAILPIT_HOST)"
  if [[ "$environment" == dev && "$host" != "$("$root/scripts/release/check-deployment.py" dev "$stack" --print-host)" ]]; then
    warn "Unexpected dev hostname for $stack."; exit 1
  fi
  callback="https://$host$callback_path"

  stage "$name ($stack$suffix)"
  if has_client "$stack" "$issuer_var" "$id_var" "$secret_var"; then
    id="$(value "$ENV_FILE" "$id_var")"
    say "$name already has a client in $ENV_FILE."
    step "In Hub's OIDC clients page ($admin_url), find $name and compare its client ID with ${BOLD}$id${RESET}."
    step "Check that it is enabled and has redirect URL ${BOLD}$callback${RESET}."
    step "Open Edit client: sign-in should be on."
    if [ -n "$api_resource" ]; then step "API resources: only ${BOLD}$api_resource${RESET} should be ticked."
    else step "API resources should be unticked."; fi
    [ -n "$scopes" ] && step "Can read this about the user: ${BOLD}$scopes${RESET}."
    [ "$claim_group" != - ] && step "Access control: ${BOLD}$claim_group${RESET}."
    note "Hub does not show the saved secret. Test sign-in in the app to verify it."
    pause "Finished inspecting?"
    if ! confirm "Register a new one and replace it?"; then return 0; fi
  fi

  say "In Hub's OIDC clients page ($admin_url), click Create client and fill in:"
  printf '\n'
  step "Name: ${BOLD}$name${RESET}"
  step "Users sign in through this client: ${BOLD}on${RESET}"
  step "Redirect URLs: ${BOLD}$callback${RESET}"
  [ -n "$scopes" ] && step "Can read this about the user: ${BOLD}$scopes${RESET}"
  [ "$claim_group" != - ] && step "Tick ${BOLD}$claim_group${RESET}"
  if [ -n "$api_resource" ]; then step "API resources: tick only ${BOLD}$api_resource${RESET}, and Save."
  else step "Leave the API resources unticked, and Save."; fi
  printf '\n'
  copy "$callback"
  say "Hub then shows the client ID and secret once. Copy them here:"

  while :; do
    ask "$id_var" "Client ID:"
    ask_secret "$secret_var" "Client secret:"
    id="${!id_var}"
    secret="${!secret_var}"
    if [ -n "$id" ] && [ -n "$secret" ]; then break; fi
    if [ -z "$id" ] && [ -z "$secret" ]; then
      warn "Left empty: $name runs with Hub sign-in off."
      SKIPPED+=("$name's Hub client (run this again when it exists)")
      pause
      return 0
    fi
    warn "Give both, or leave both empty: the app won't start with only one."
  done

  write_env "$issuer_var" "$issuer"
  write_env "$id_var" "$id"
  write_env "$secret_var" "$secret"
  UPDATED_STACKS+=("$stack$suffix")
  pause
}

# each_client COMMAND runs COMMAND with the details of every app's client.
each_client() {
  "$1" utantill "Utantill" UTANTILL_HUB_ISSUER UTANTILL_HUB_CLIENT_ID UTANTILL_HUB_CLIENT_SECRET \
    /api/auth/callback "Basic profile" "Utantill access control"
  "$1" klokkylen "Klokkylen" KLOKKYLEN_HUB_ISSUER KLOKKYLEN_HUB_CLIENT_ID KLOKKYLEN_HUB_CLIENT_SECRET \
    /api/auth/callback "Basic profile" "Klokkylen access control"
  "$1" csk-bookie "Bookie" BOOKIE_HUB_ISSUER BOOKIE_HUB_CLIENT_ID BOOKIE_HUB_CLIENT_SECRET \
    /api/staff/hub/callback "Basic profile" "Bookie access control" "Refresh the choir website"
  "$1" chalmers-sangkor "Chalmers Sångkör website" HUB_ISSUER OIDC_CLIENT_ID OIDC_CLIENT_SECRET \
    /api/admin/oidc/callback/ "Basic profile" "Website access control"
  if [ "$environment" != dev ]; then
    "$1" csk-ops "CSK Ops" HUB_ISSUER HUB_CLIENT_ID HUB_CLIENT_SECRET \
      /api/auth/callback "Basic profile" "Website access control"
  fi
  if [ "$environment" = production ]; then
    "$1" observability "Grafana" GRAFANA_HUB_ISSUER GRAFANA_HUB_CLIENT_ID GRAFANA_HUB_CLIENT_SECRET \
      /login/generic_oauth "Basic profile" "Website access control"
    "$1" mailpit "Mailpit" MAILPIT_HUB_ISSUER MAILPIT_HUB_CLIENT_ID MAILPIT_HUB_CLIENT_SECRET \
      /oauth2/callback "Basic profile" "Website access control"
  fi
}

UPDATED_STACKS=()
HAVE_CLIENT=""
CHOSEN=" "
TOTAL_STAGES=2 # signing in and the last one. choose adds one for each app.
each_client choose
if [ "$CHOSEN" = " " ]; then
  say "Every app already has a client in $environment Hub: $HAVE_CLIENT."
  say "To check or replace one, name it: $0${suffix:+ --$environment} ${HAVE_CLIENT##*, }"
  exit 0
fi

banner "Hub sign-in clients ($environment)"

stage "Sign in to Hub"
say "Each app signs its users in with Hub. You'll create one client per app in"
say "$environment Hub, and this wizard writes its ID and secret into .secrets/."
printf '\n'
if command -v curl >/dev/null 2>&1; then
  if curl -fsS --max-time 10 "$issuer/.well-known/openid-configuration" >/dev/null 2>&1; then
    note "✓ $issuer answers as an OIDC issuer"
  else
    warn "$issuer/.well-known/openid-configuration didn't answer."
    warn "Is $hub_host deployed? The clients can wait until it is."
    confirm "Continue anyway?" || exit 1
  fi
fi
open_url "$admin_url"
step "Sign in as a Hub Admin, so you see the OIDC clients page."
[ -z "$HAVE_CLIENT" ] || note "Skipping the apps that already have a client: $HAVE_CLIENT."
pause "Signed in?"

each_client client

stage "Encrypt, commit and deploy"
if (( ${#UPDATED_STACKS[@]} )); then
  say "The new values are only in .secrets/ so far. For each of these stacks:"
  for stack in "${UPDATED_STACKS[@]}"; do step "$stack"; done
  printf '\n'
  if [[ "$environment" == dev && "${DEV_SECRETS_WIZARD:-}" == 1 ]]; then
    say "Return to the dev secrets wizard to encrypt and commit the files."
    exit 0
  fi
  step "Run scripts/csk secrets encrypt $environment"
  step "Review the encrypted Git diff, then commit and push the encrypted files."
  step "Use scripts/csk portainer plan and apply for each stack (docs/environment.md)."
  step "Sign in to the app with a Hub account to check."
  note "A replaced client's old secret still works until you disable that client in Hub."
else
  say "Nothing changed, so there's nothing to update in Portainer."
fi
pause "Done?"

ENV_FILE="$out/"
finish
