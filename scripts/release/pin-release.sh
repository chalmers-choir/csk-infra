#!/usr/bin/env bash
# Pins one app release's images in a pins file, after checking them. The deploy workflow runs it for
# staging/<app>/compose.yml and production/<app>/compose.yml (docs/releases.md).
#
#   scripts/release/pin-release.sh <pins file> <app> <version> <image reference>...
#   scripts/release/pin-release.sh --current <pins file> <app>    # prints the version the file pins
#
# Each reference must be ghcr.io/<owner>/<image>:<version>@sha256:<digest>, from an allowed owner,
# one of the app's own images, at exactly <version>, and the release must list every one of the
# app's images. It replaces each image wherever the file references it, whatever its old pin, and
# changes nothing else.

set -euo pipefail

owners="chalmers-choir"

# The images each app may change.
images_of() {
  case "$1" in
    csk-hub) echo "csk-hub-api csk-hub-web" ;;
    csk-bookie) echo "csk-bookie-api csk-bookie-web" ;;
    klokkylen) echo "klokkylen-api klokkylen-web" ;;
    utantill) echo "utantill" ;;
    chalmers-sangkor) echo "chalmers-sangkor" ;;
    *) echo "Unknown app $1" >&2; return 1 ;;
  esac
}

if [ "${1:-}" = --current ]; then
  [ $# -eq 3 ] || { echo "Usage: $0 --current <pins file> <app>" >&2; exit 2; }
  allowed="$(images_of "$3")"
  first="${allowed%% *}"
  grep -oE "ghcr\.io/($owners)/$first:[^@[:space:]]+" "$2" | head -n 1 | sed 's/.*://'
  exit 0
fi

[ $# -ge 4 ] || { echo "Usage: $0 <pins file> <app> <version> <image reference>..." >&2; exit 2; }
file="$1" app="$2" version="$3"
shift 3
allowed="$(images_of "$app")"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || { echo "Not a version: $version" >&2; exit 1; }
[ -f "$file" ] || { echo "No such file: $file" >&2; exit 1; }

seen=""
for ref in "$@"; do
  [[ "$ref" =~ ^ghcr\.io/($owners)/([a-z0-9-]+):([^@]+)@sha256:[0-9a-f]{64}$ ]] || { echo "Not a pinned GHCR reference: $ref" >&2; exit 1; }
  image="${BASH_REMATCH[2]}" tag="${BASH_REMATCH[3]}"
  [[ " $allowed " == *" $image "* ]] || { echo "$image is not one of $app's images ($allowed)" >&2; exit 1; }
  [ "$tag" = "$version" ] || { echo "$ref is not version $version" >&2; exit 1; }
  grep -qE "ghcr\.io/($owners)/$image:" "$file" || { echo "$file does not use $image" >&2; exit 1; }
  [[ " $seen " != *" $image "* ]] || { echo "Duplicate image $image" >&2; exit 1; }
  seen="$seen $image"
done
for image in $allowed; do
  [[ " $seen " == *" $image "* ]] || { echo "The release lists no reference for $image" >&2; exit 1; }
done

# Only after every reference passed: replace each image wherever the file references it.
for ref in "$@"; do
  [[ "$ref" =~ ^ghcr\.io/($owners)/([a-z0-9-]+): ]]
  image="${BASH_REMATCH[2]}"
  tmp="$(mktemp)"
  sed -E "s#ghcr\.io/($owners)/$image:[^[:space:]]+#$ref#g" "$file" >"$tmp"
  cat "$tmp" >"$file"
  rm -f "$tmp"
done
