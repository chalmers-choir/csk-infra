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
for environment in staging production; do
  current=$(scripts/pin-release.sh --current "$environment/$app/compose.yml" "$app")
  [[ "$version" != "$current" ]] || continue
  fetch_tag "$current"
  if ! git -C "$tmp" diff --quiet "v$current" "$sha" -- "$path" .env.example deploy/.env.example deploy/stack.env.example; then
    echo "Migration or configuration changes since $environment $current require operator review." >&2
    exit 1
  fi
done
