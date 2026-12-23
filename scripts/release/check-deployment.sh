#!/usr/bin/env bash
# Checks that a stack serves the release its pins file names, after Portainer has deployed it. The
# "Check deployment" workflow runs it after each deployment; run it by hand the same way.
#
#   scripts/release/check-deployment.sh <environment> <app> [--timeout <seconds>] [--print-host]
#
#   environment   production, staging or dev
#   app           csk-hub, csk-bookie, klokkylen, utantill or chalmers-sangkor
#
# It reads the version <environment>/<app>/compose.yml pins (scripts/release/pin-release.sh --current),
# then polls https://<host>/api/health until it answers 200 with that version, and loads the front
# page. Every app serves /api/health the same way: {"status":"ok","version":"<version>"} once its
# database answers, 503 before (the application contract in chalmers-choir/.github).
#
# The default timeout, 20 minutes, covers Portainer's five-minute poll and Chalmers Sångkör's
# first-start build (up to ten). It prints what it saw and exits 1 if the check fails.
#
# Needs bash, curl and jq.

set -euo pipefail

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }

print_host=false
timeout=1200
args=()
while [ $# -gt 0 ]; do
  case "$1" in
    --print-host) print_host=true; shift ;;
    --timeout) timeout="${2:-}"; shift 2 ;;
    -h | --help) usage; exit 0 ;;
    *) args+=("$1"); shift ;;
  esac
done
[ ${#args[@]} -eq 2 ] || { usage >&2; exit 2; }
environment="${args[0]}" app="${args[1]}"

# Each stack's PUBLIC_HOST (docs/architecture.md).
host_of() {
  local prefix=""
  [ "$environment" = production ] || prefix="$environment-"
  case "$app" in
    csk-hub) echo "${prefix}portal.chalmerssangkor.se" ;;
    csk-bookie) echo "${prefix}bookie.chalmerssangkor.se" ;;
    klokkylen) echo "${prefix}klokkylen.chalmerssangkor.se" ;;
    utantill) echo "${prefix}utantill.chalmerssangkor.se" ;;
    chalmers-sangkor) [ "$environment" != production ] && echo "$environment.chalmerssangkor.se" || echo "chalmerssangkor.se" ;;
    *) echo "Unknown app $app" >&2; return 1 ;;
  esac
}

case "$environment" in
  production | staging | dev) ;;
  *) echo "Environment must be production, staging or dev, not $environment" >&2; exit 2 ;;
esac
host="$(host_of)"
if $print_host; then echo "$host"; exit 0; fi
root="$(cd "$(dirname "$0")/../.." && pwd)"
if [[ "$environment" == dev ]]; then
  git -C "$root" fetch --quiet origin refs/heads/dev
  expected="$(git -C "$root" show "FETCH_HEAD:dev/$app/compose.yml" | "$root/scripts/release/pin-release.sh" --current /dev/stdin "$app")"
else
  expected="$("$root/scripts/release/pin-release.sh" --current "$root/$environment/$app/compose.yml" "$app")"
fi
[ -n "$expected" ] || { echo "$environment/$app/compose.yml pins no version" >&2; exit 1; }

echo "Waiting for https://$host to serve $app $expected (at most ${timeout}s)"
deadline=$((SECONDS + timeout))
last=""
while :; do
  # -L: Chalmers Sångkör redirects /api/health to /api/health/.
  body="$(curl -sSL --max-time 10 -w '\n%{http_code}' "https://$host/api/health" 2>&1 || true)"
  code="${body##*$'\n'}" body="${body%$'\n'*}"
  version="$(jq -r '.version // empty' <<< "$body" 2>/dev/null || true)"
  seen="$code ${version:-no version}"
  [ "$seen" != "$last" ] && echo "  /api/health: $seen" && last="$seen"
  if [[ "$code" == 200 && "$version" == "$expected" ]] && jq -e '.status == "ok"' <<<"$body" >/dev/null; then
    case "$environment/$app/$expected" in
      */csk-hub/*|*/csk-bookie/*|*/klokkylen/*)
        marker="$(curl -fsS --max-time 5 "https://$host/build-version.txt" || true)"
        [[ "$marker" == "$expected" ]] && break
        last="web marker ${marker:-unavailable}" ;;
      *) break ;;
    esac
  fi
  if [ $SECONDS -ge $deadline ]; then
    echo "✗ $app on $host did not serve $expected within ${timeout}s; last answer: $seen" >&2
    exit 1
  fi
  sleep 20
done

page="$(curl -sSL --max-time 30 -o /dev/null -w '%{http_code}' "https://$host/" || true)"
if [ "$page" != 200 ]; then
  echo "✗ $app serves $expected, but https://$host/ answered $page" >&2
  exit 1
fi
echo "✓ $app serves $expected on https://$host, and the front page loads"
