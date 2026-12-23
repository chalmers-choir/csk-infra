#!/usr/bin/env bash
# Checks that every stack's compose.yml and stack.env.example name the same variables. An app split
# into base/<app>/ is checked there; its production and staging pins files must read no variables.
#
#   scripts/validation/check-env.sh
#
# A variable the Compose file reads but the example doesn't list would be missing from Portainer
# and from generate-secrets.sh; one the example lists but nothing reads is left over. Either way
# the stack and its documentation have drifted. CI runs this on every pull request.
#
# Needs bash, grep, sed and sort.

set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
failed=0

for dir in "$root"/infrastructure/*/ "$root"/base/*/ "$root"/production/*/ "$root"/staging/*/; do
  [ -d "$dir" ] || continue
  stack="${dir#"$root"/}"
  stack="${stack%/}"
  compose="$dir/compose.yml"
  example="$dir/stack.env.example"
  [ -f "$compose" ] || continue

  # A pins file over base/<app>/: its variables live in the base file and its example, so the pins
  # file must read none of its own.
  app="$(basename "$dir")"
  case "$stack" in production/* | staging/*)
    if [ -d "$root/base/$app" ]; then
      if grep -qE '\$\{[A-Za-z_]' <<<"$(sed 's/\$\$//g' "$compose")"; then
        echo "✖ $stack: a pins file over base/$app reads variables; move them to base/$app/compose.yml"
        failed=1
      else
        echo "✓ $stack (pins over base/$app)"
      fi
      continue
    fi
    ;;
  esac
  if [ ! -f "$example" ]; then
    echo "✖ $stack: no stack.env.example"
    failed=1
    continue
  fi

  # ${NAME}, ${NAME:-…} and ${NAME:?…}; $$ is a literal dollar for the container's own shell.
  read_vars="$(sed 's/\$\$//g' "$compose" | grep -oE '\$\{[A-Za-z_][A-Za-z0-9_]*' | sed 's/^\${//' | sort -u || true)"
  listed_vars="$(sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' "$example" | sort -u)"

  missing="$(comm -23 <(printf '%s\n' "$read_vars") <(printf '%s\n' "$listed_vars") | sed '/^$/d' | tr '\n' ' ')"
  unused="$(comm -13 <(printf '%s\n' "$read_vars") <(printf '%s\n' "$listed_vars") | sed '/^$/d' | tr '\n' ' ')"

  if [ -n "$missing" ]; then
    echo "✖ $stack: compose.yml reads variables stack.env.example doesn't list: $missing"
    failed=1
  fi
  if [ -n "$unused" ]; then
    echo "✖ $stack: stack.env.example lists variables compose.yml doesn't read: $unused"
    failed=1
  fi
  if [ -z "$missing" ] && [ -z "$unused" ]; then
    echo "✓ $stack"
  fi
done

if [ "$failed" -ne 0 ]; then
  echo
  echo "Make compose.yml and stack.env.example agree (docs/environment.md#adding-changing-or-removing-a-variable)."
  exit 1
fi
