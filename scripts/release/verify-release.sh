#!/usr/bin/env bash
# Validate an automatic dispatch against the app's public release and the pins we actually run.
set -euo pipefail
app=$1 version=$2 sha=$3 url=$4
shift 4
repo="chalmers-choir/$app"
[[ "$sha" =~ ^[a-f0-9]{40}$ && "$url" == "https://github.com/$repo/releases/tag/v$version" ]]
release=$(gh api "repos/$repo/releases/tags/v$version")
jq -e --arg url "$url" '(.draft == false) and .html_url == $url' <<<"$release" >/dev/null
for image; do
  jq -er .body <<<"$release" | grep -Fx -- "- \`$image\`" >/dev/null
done
# Compare with production too. The previous published version may never have deployed.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git init -q "$tmp"
fetch_tag() {
  git -C "$tmp" fetch -q --depth=1 "https://github.com/$repo.git" "refs/tags/v$1:refs/tags/v$1"
}
fetch_tag "$version"
[[ "$(git -C "$tmp" rev-parse "v$version^{commit}")" == "$sha" ]]
[[ "$(git -C "$tmp" show "$sha:VERSION")" == "$version" ]]
path=apps/api/drizzle
[[ "$app" != chalmers-sangkor ]] || path=drizzle
# stdout contains only review reasons. A failed comparison must still abort the run.
check_changes() {
  local kind=$1
  shift
  if git -C "$tmp" diff --exit-code "$@" >/dev/null; then
    return 0
  else
    local status=$?
    [[ $status == 1 ]] || exit "$status"
    echo "- $kind changes since $environment $current."
  fi
}

for environment in staging production; do
  current=$(scripts/release/pin-release.sh --current "$environment/$app/compose.yml" "$app")
  [[ "$version" != "$current" ]] || continue
  fetch_tag "$current"
  check_changes Migration "v$current" "$sha" -- "$path"
  check_changes Configuration -I '^[[:space:]]*#' "v$current" "$sha" -- \
    .env.example deploy/.env.example deploy/stack.env.example
done
