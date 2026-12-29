#!/usr/bin/env bash
#
# Creates or renews CSK_INFRA_TOKEN in the apps' repositories (docs/credentials.md).
#
#   scripts/setup/wizard-infra-token.sh                every app
#   scripts/setup/wizard-infra-token.sh --dev [app …]  only where it is missing, or the apps you name

set -euo pipefail

# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"

set +x
TOTAL_STAGES=3
ENV_FILE=/dev/null
repos=(csk-hub utantill csk-bookie klokkylen chalmers-sangkor csk-ops)
case "${1:-}" in
  --dev)
    shift
    if (( $# )); then
      for app in "$@"; do
        case "$app" in
          csk-hub|csk-bookie|klokkylen|utantill|chalmers-sangkor|csk-ops) ;;
          *) warn "Unknown app $app"; exit 2 ;;
        esac
      done
      repos=("$@")
    else
      missing=()
      for repo in "${repos[@]}"; do
        if ! names=$(gh secret list -R "chalmers-choir/$repo" --json name --jq '.[].name'); then
          warn "$repo: could not check CSK_INFRA_TOKEN. Verify gh access."
          exit 1
        elif grep -qx CSK_INFRA_TOKEN <<<"$names"; then
          note "$repo: CSK_INFRA_TOKEN is already configured."
        else
          missing+=("$repo")
        fi
      done
      if (( ${#missing[@]} == 0 )); then exit 0; fi
      repos=("${missing[@]}")
    fi ;;
  "") ;;
  *) echo "Usage: $0 [--dev [app ...]]" >&2; exit 2 ;;
esac
export GH_HOST=github.com
[[ -t 0 ]] || { warn "Run in a terminal for hidden entry."; exit 1; }

stage "Review deployment secret destinations"
gh auth status --hostname github.com >/dev/null || { warn "Run gh auth login --hostname github.com first."; exit 1; }
for repo in "${repos[@]}"; do step "chalmers-choir/$repo"; done
warn "Repository secrets override any shared organisation secret."
confirm "Continue with repository secrets?" || exit 0

stage "Create or reuse a fine-grained GitHub token"
if confirm "Open GitHub to generate a new token?"; then
  open_url 'https://github.com/settings/personal-access-tokens/new?name=csk-infra+propose+deployments&target_name=chalmers-choir&actions=write'
  step "Check the owner is chalmers-choir. Choose an expiry and record it privately."
  step "Repository access → Only select repositories → csk-infra only."
  step "Give Actions read and write access. Leave other permissions at their defaults."
  step "Generate token and copy it now. Keep it available until all requested writes succeed."
  note "If pending, ask an owner to approve under organisation Settings → Personal access tokens → Pending requests."
else
  step "Retrieve your existing fine-grained token for csk-infra from your password manager."
fi
unset deployment_token
deployment_token=""
ask_secret deployment_token "Paste the token (hidden):"
[[ "$deployment_token" =~ ^github_pat_[a-zA-Z0-9_]+$ ]] || { warn "Expected a fine-grained GitHub token."; exit 1; }
confirm "Is this token approved and scoped to csk-infra with Actions read and write?" || exit 0

stage "Install CSK_INFRA_TOKEN"
say "Repositories under chalmers-choir: ${repos[*]}"
confirm "Set or replace CSK_INFRA_TOKEN in the listed repositories?" || exit 0
for repo in "${repos[@]}"; do
  target="github.com/chalmers-choir/$repo"
  say "$target"
  before=${#WRITTEN_SECRET[@]}
  GH_REPO="$target" set_secret CSK_INFRA_TOKEN "$deployment_token"
  if (( ${#WRITTEN_SECRET[@]} == before )); then
    SKIPPED[${#SKIPPED[@]} - 1]="gh secret set CSK_INFRA_TOKEN -R $target"
  else
    WRITTEN_SECRET[before]="$repo"
  fi
done
unset deployment_token
if (( ${#SKIPPED[@]} )); then
  warn "Incomplete. Retry these commands with the same token before retiring the old one:"
  for retry in "${SKIPPED[@]}"; do step "$retry"; done
  exit 1
fi
finish
note "Check the next Propose deployment runs before revoking the old token."
