#!/usr/bin/env bash
# Called only after Check deployment verifies a staging push on main.
set -euo pipefail
app=$1
file="staging/$app/compose.yml"
version=$(scripts/release/pin-release.sh --current "$file" "$app")
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 0

# Ignore unrelated edits, rollbacks and PRs without a verified deployment request.
pulls=$(gh api "repos/$GITHUB_REPOSITORY/commits/$GITHUB_SHA/pulls")
metadata=$(jq -r --arg commit "$GITHUB_SHA" --arg bot "${BOT_SLUG}[bot]" \
  --arg branch "deploy-staging/$app-$version" '
  .[] | select(.merge_commit_sha == $commit and .merged_at and .base.ref == "main"
    and .head.ref == $branch and .user.login == $bot) | .body // empty' <<<"$pulls" |
  sed -nE 's/^<!-- CSK-Continue: ([a-f0-9]{40}) (yes|no|unknown) -->[[:space:]]*$/\1 \2/p')
[[ -n "$metadata" ]] || exit 0
[[ "$metadata" != *$'\n'* ]] || exit 1
read -r RELEASE_SHA migrations <<<"$metadata"
export RELEASE_SHA

# Use the digests that passed staging, then validate them against the public release.
images=$(grep -oE 'ghcr\.io/chalmers-choir/[a-z0-9-]+:[^@[:space:]]+@sha256:[a-f0-9]{64}' "$file" | sort -u)
CONTINUE_STAGING=true scripts/release/deploy-release.sh --app "$app" --version "$version" \
  --release-url "https://github.com/chalmers-choir/$app/releases/tag/v$version" \
  --migrations "$migrations" "${images//$'\n'/ }"
