#!/usr/bin/env bash
# Succeeds if version $1 is newer than version $2 by semver precedence, so staging never moves back.
#
#   scripts/release/version-newer.sh 0.4.0-beta.1 0.3.1   # succeeds
#   scripts/release/version-newer.sh 0.3.1 0.4.0-beta.1   # fails
#
# Versions are X.Y.Z with an optional -prerelease, without the v. Precedence: 0.3.1 < 0.4.0-beta.1
# < 0.4.0-beta.2 < 0.4.0-rc.1 < 0.4.0. Equal versions are not newer.

set -euo pipefail

pattern='^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'
for v in "$@"; do [[ "$v" =~ $pattern ]] || { echo "Not a version: $v" >&2; exit 2; }; done
[ $# -eq 2 ] || { echo "Usage: $0 <version> <than version>" >&2; exit 2; }

# Prints 1, 0 or -1 as $1 is greater than, equal to or less than $2.
compare_identifier() {
  local a="$1" b="$2"
  if [[ "$a" =~ ^[0-9]+$ && "$b" =~ ^[0-9]+$ ]]; then
    if ((10#$a > 10#$b)); then echo 1; elif ((10#$a < 10#$b)); then echo -1; else echo 0; fi
  elif [[ "$a" =~ ^[0-9]+$ ]]; then echo -1 # numeric identifiers sort before alphanumeric ones
  elif [[ "$b" =~ ^[0-9]+$ ]]; then echo 1
  elif [[ "$a" > "$b" ]]; then echo 1
  elif [[ "$a" < "$b" ]]; then echo -1
  else echo 0
  fi
}

compare() {
  local a_core="${1%%-*}" b_core="${2%%-*}" a_pre="" b_pre="" i c
  [[ "$1" == *-* ]] && a_pre="${1#*-}"
  [[ "$2" == *-* ]] && b_pre="${2#*-}"
  local -a a_parts b_parts
  IFS=. read -r -a a_parts <<<"$a_core"
  IFS=. read -r -a b_parts <<<"$b_core"
  for i in 0 1 2; do
    c="$(compare_identifier "${a_parts[i]}" "${b_parts[i]}")"
    [ "$c" = 0 ] || { echo "$c"; return; }
  done
  # The same X.Y.Z: a release is newer than any of its pre-releases.
  if [ -z "$a_pre" ] && [ -z "$b_pre" ]; then echo 0; return; fi
  if [ -z "$a_pre" ]; then echo 1; return; fi
  if [ -z "$b_pre" ]; then echo -1; return; fi
  IFS=. read -r -a a_parts <<<"$a_pre"
  IFS=. read -r -a b_parts <<<"$b_pre"
  for ((i = 0; i < ${#a_parts[@]} && i < ${#b_parts[@]}; i++)); do
    c="$(compare_identifier "${a_parts[i]}" "${b_parts[i]}")"
    [ "$c" = 0 ] || { echo "$c"; return; }
  done
  # All shared identifiers equal: more identifiers is newer (rc.1.1 > rc.1).
  if ((${#a_parts[@]} > ${#b_parts[@]})); then echo 1
  elif ((${#a_parts[@]} < ${#b_parts[@]})); then echo -1
  else echo 0
  fi
}

[ "$(compare "$1" "$2")" = 1 ]
