#!/usr/bin/env bash
#
# Checks that every image a stack uses can be pulled without signing in, and shows how to publish one.

set -euo pipefail

# shellcheck source=scripts/setup/wizard-library.sh
source "$(dirname "$0")/wizard-library.sh"

cd "$(dirname "$0")/../.."
for tool in curl jq; do command -v "$tool" >/dev/null || { warn "Install $tool first."; exit 1; }; done

# Ignore curl configuration and request a fresh anonymous pull token.
probe() {
  local path=$1 digest=$2 response code token
  local opts=(-q -sS --max-time 20 -w '\n%{http_code}')
  response=$(curl "${opts[@]}" "https://ghcr.io/token?service=ghcr.io&scope=repository:$path:pull") || return 2
  code=${response##*$'\n'}
  case "$code" in
    401|403) return 1 ;;
    200) ;;
    *) warn "Token request returned HTTP $code"; return 2 ;;
  esac
  token=$(jq -er '.token // .access_token | select(length > 0)' <<< "${response%$'\n'*}") || return 2
  code=$(curl "${opts[@]}" -o /dev/null -H "Authorization: Bearer $token" \
    -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json' \
    "https://ghcr.io/v2/$path/manifests/$digest") || return 2
  case "$code" in
    *200) return 0 ;;
    *401|*403) return 1 ;;
    *) warn "Manifest returned HTTP ${code##*$'\n'}"; return 2 ;;
  esac
}

pins=$(awk '$1 == "image:" {print $2}' production/*/compose.yml staging/*/compose.yml dev/*/compose.yml | sort -u)
[[ -n "$pins" ]] || { warn "No image pins found."; exit 1; }
TOTAL_STAGES=$(wc -l <<< "$pins" | tr -d ' ')
while read -r pin <&3; do
  stage "$pin"
  if [[ ! "$pin" =~ ^ghcr[.]io/(chalmers-choir/([a-z0-9-]+)):[^@]+@(sha256:[a-f0-9]{64})$ ]]; then
    warn "Unexpected image reference."
    SKIPPED+=("$pin")
    continue
  fi
  path=${BASH_REMATCH[1]} package=${BASH_REMATCH[2]} digest=${BASH_REMATCH[3]}
  if probe "$path" "$digest"; then
    say "Anonymous manifest pull succeeded."
    continue
  elif [[ $? == 1 ]]; then
    warn "Anonymous access denied. Verify the package and all its versions are safe to publish."
    warn "GitHub cannot make a public package private again."
    if confirm "Review $package for public access?"; then
      open_url "https://github.com/orgs/chalmers-choir/packages/container/$package/settings"
      step "If needed, go to chalmers-choir → Packages → $package → Package settings."
      step "If private and approved for publication, choose Danger Zone → Change visibility → Public."
      step "Check the name and confirm on GitHub. If already public, check the pinned digest."
      pause "Press Enter to retry anonymously."
      if probe "$path" "$digest"; then say "Verified."; continue; fi
    fi
  fi
  warn "Could not verify $pin. Check connectivity, permissions and the pinned digest."
  SKIPPED+=("$pin")
  pause
done 3<<< "$pins"
if (( ${#SKIPPED[@]} )); then
  warn "Unverified images:"
  for pin in "${SKIPPED[@]}"; do step "$pin"; done
  exit 1
fi
finish
say "Verified $TOTAL_STAGES image pins anonymously."
