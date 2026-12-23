#!/usr/bin/env bash
# Checks every stack's Compose files the way Portainer and CI read them. CI runs it on every PR.
#
#   scripts/validation/check-stacks.sh
#
# - each infrastructure/ stack is valid on its own;
# - each app's base file merged with each of its pins files is valid, as Portainer deploys it;
# - every base and pins file is valid on its own too, because Portainer checks each file of a stack
#   separately before merging them (docs/architecture.md);
# - every app refuses a missing or empty S3_ENDPOINT, so no stack falls back to production's storage;
# - every app's migrate runs `bun run db:migrate`, the command every app image provides.
#
# Required variables get a placeholder, so ${NAME:?…} doesn't stop the check. Needs docker compose.

set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root"
placeholders="$(mktemp)"
trap 'rm -f "$placeholders"' EXIT
failed=0

# Every variable its stack.env.example lists, set to "placeholder".
use_example() { sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1=placeholder/p' "$1/stack.env.example" >"$placeholders"; }

check() { # <label> <compose file>...
  local label="$1" args=() file
  shift
  for file in "$@"; do args+=(-f "$file"); done
  if out="$(docker compose "${args[@]}" --env-file "$placeholders" config --quiet 2>&1)"; then
    echo "✓ $label"
  else
    echo "✖ $label: $out"
    failed=1
  fi
}

# The S3_ENDPOINT value or values Compose gives the app, or a failure if it refuses the file.
endpoint() { docker compose -f "$1" --env-file "$placeholders" config 2>/dev/null | sed -n 's/^ *S3_ENDPOINT: *//p' | sort -u; }

check_endpoint() { # <app base dir>
  local file="$1/compose.yml" problem=""
  sed -i.bak '/^S3_ENDPOINT=/d' "$placeholders"
  if endpoint "$file" >/dev/null; then problem="accepts a missing S3_ENDPOINT"; fi
  echo 'S3_ENDPOINT=' >>"$placeholders"
  if endpoint "$file" >/dev/null; then problem="accepts an empty S3_ENDPOINT"; fi
  sed -i.bak 's|^S3_ENDPOINT=.*|S3_ENDPOINT=https://explicit.example|' "$placeholders"
  if [ "$(endpoint "$file")" != https://explicit.example ]; then problem="doesn't pass on S3_ENDPOINT"; fi
  rm -f "$placeholders.bak"
  if [ -z "$problem" ]; then
    echo "✓ $1: requires S3_ENDPOINT"
  else
    echo "✖ $1: $problem"
    failed=1
  fi
}

for dir in infrastructure/*/; do
  dir="${dir%/}"
  use_example "$dir"
  check "$dir" "$dir/compose.yml"
done

for dir in base/*/; do
  dir="${dir%/}"
  app="${dir#base/}"
  use_example "$dir"
  check_endpoint "$dir"
  use_example "$dir"
  check "$dir on its own" "$dir/compose.yml"
  if grep -qF 'command: ["bun", "run", "db:migrate"]' "$dir/compose.yml"; then
    echo "✓ $dir: migrate runs bun run db:migrate"
  else
    echo "✖ $dir: migrate doesn't run bun run db:migrate"
    failed=1
  fi
  for env in production staging; do
    pins="$env/$app/compose.yml"
    [ -f "$pins" ] || continue
    check "$pins on its own" "$pins"
    check "$dir + $pins" "$dir/compose.yml" "$pins"
  done
done

# An app not split into base/ yet: its production file is the whole stack.
for dir in production/*/; do
  dir="${dir%/}"
  app="${dir#production/}"
  [ -d "base/$app" ] && continue
  use_example "$dir"
  check "$dir" "$dir/compose.yml"
done

exit "$failed"
