#!/usr/bin/env bash
# Deploys one app release: to staging through a PR, and to production through a checked PR. The
# "Propose deployment" workflow runs exactly this; in an emergency, run it from your own machine
# (docs/emergency.md). It opens the same branches, commits and PRs either way.
#
#   scripts/release/deploy-release.sh --app <app> --version <version> --release-url <url> \
#     [--migrations yes|no|unknown] [--dry-run] <image reference>...
#
#   0.3.0-rc.1, 0.3.0-beta.2   a test release: staging only
#   0.3.0                      a real release: staging, and the PR "Deploy <app> <version>"
#
# Staging takes the release only if its version is newer than the one staging/<app>/compose.yml pins
# (scripts/release/version-newer.sh); it opens "Deploy <app> <version> to staging" and merges it unless review is required. Main
# takes changes only through PRs. Image references are checked by scripts/release/pin-release.sh.
#
# It works in a temporary worktree of origin/main and never touches your checkout. --dry-run makes
# both changes there and prints them, the PR bodies included, without pushing or opening anything.
#
# Needs git, gh (logged in, with write access to this repository) and bash.

set -euo pipefail

usage() { awk 'NR > 1 && /^#/ { sub(/^# ?/, ""); print; next } NR > 1 { exit }' "$0"; }

app="" version="" release_url="" migrations=unknown dry_run=false
images=()
while [ $# -gt 0 ]; do
  case "$1" in
    --app) app="${2:-}"; shift 2 ;;
    --version) version="${2:-}"; shift 2 ;;
    --release-url) release_url="${2:-}"; shift 2 ;;
    --migrations) migrations="${2:-}"; shift 2 ;;
    --dry-run) dry_run=true; shift ;;
    -h | --help) usage; exit 0 ;;
    -*) echo "Unknown option $1" >&2; usage >&2; exit 2 ;;
    *) images+=("$1"); shift ;;
  esac
done
# Accept references as separate arguments or as one space-separated list, as zsh passes "$list".
read -r -a images <<<"${images[*]+"${images[*]}"}"
[ -n "$app" ] && [ -n "$version" ] && [ -n "$release_url" ] && [ ${#images[@]} -gt 0 ] || { usage >&2; exit 2; }
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]] || { echo "Not a version: $version" >&2; exit 1; }
case "$migrations" in yes | no | unknown) ;; *) echo "--migrations is yes, no or unknown" >&2; exit 2 ;; esac

scripts="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$scripts/../.." && pwd)"
repo="${GITHUB_REPOSITORY:-$(cd "$root" && gh repo view --json nameWithOwner -q .nameWithOwner)}"
server="${GITHUB_SERVER_URL:-https://github.com}"
if [ "${GITHUB_ACTIONS:-}" = true ]; then
  opened="Opened automatically when the release was published."
else
  opened="Opened by hand with \`scripts/release/deploy-release.sh\`."
fi

note() { echo "▸ $*"; }
# Plain-text notices; in GitHub Actions they also show on the run's summary.
notice() { if [ "${GITHUB_ACTIONS:-}" = true ]; then echo "::notice::$*"; else echo "▸ $*"; fi; }

# A plain X.Y.Z is a real release; anything with a -suffix is a test release, staging only.
real=false
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && real=true
$real || notice "$version is a test release: staging only, no production PR."

# Work in a throwaway worktree of origin/main, so a local run can't pick up stray changes.
git -C "$root" fetch -q origin main
work="$(mktemp -d)"
created=()
cleanup() {
  git -C "$root" worktree remove --force "$work" >/dev/null 2>&1 || rm -rf "$work"
  # The branches live on GitHub now; drop the local copies the worktree made.
  local b
  for b in "${created[@]+"${created[@]}"}"; do git -C "$root" branch -q -D "$b" 2>/dev/null || true; done
}
trap cleanup EXIT
git -C "$root" worktree add -q --detach "$work" origin/main
cd "$work"
if [ "${GITHUB_ACTIONS:-}" = true ]; then
  git config user.name "${BOT_SLUG:-github-actions}[bot]"
  git config user.email "${BOT_SLUG:-github-actions}[bot]@users.noreply.github.com"
fi

pin() { # <file>: pins the release's images in a pins file
  local out
  if ! out="$("$scripts/pin-release.sh" "$1" "$app" "$version" "${images[@]}" 2>&1)"; then
    echo "$out" >&2
    exit 1
  fi
}

# Opens the PR for $branch with body file $2 and title $3, or updates its body if it's open.
open_pr() {
  local branch="$1" body="$2" title="$3"
  if [ "$(gh pr view "$branch" -R "$repo" --json state -q .state 2>/dev/null || true)" = OPEN ]; then
    gh pr edit "$branch" -R "$repo" --body-file "$body" >/dev/null
    gh pr view "$branch" -R "$repo" --json url -q .url
  else
    gh pr create -R "$repo" --base main --head "$branch" --title "$title" --body-file "$body"
  fi
}

# ---- Staging ------------------------------------------------------------------------------------
automatic=false
review=""
if [[ -n "${RELEASE_SHA:-}" ]]; then
  automatic=true
  review=$(scripts/release/verify-release.sh "$app" "$version" "$RELEASE_SHA" "$release_url" "${images[@]}")
fi
if [[ "$migrations" != no ]]; then
  review="- Release migration status: $migrations."${review:+$'\n'$review}
fi

continuing=${CONTINUE_STAGING:-false}
if $continuing; then
  $automatic && $real || exit 1
  review="- Staging required manual review."${review:+$'\n'$review}
fi

review_instructions() {
  [[ -n "$review" ]] || return 0
  echo
  echo "**Manual merge required.**"
  echo "$review"
  echo
  echo "Check SQL, backups and rollback compatibility. Update stack configuration and Portainer variables before merging."
  echo "See [deployment policy]($server/$repo/blob/main/docs/deployment-policy.md)."
  if [[ "$1" == staging ]] && $real; then
    if $automatic; then
      echo "After merge, Check deployment verifies staging and opens a production PR for manual review."
      echo "<!-- CSK-Continue: $RELEASE_SHA $migrations -->"
    else
      echo "After staging is healthy, repeat this deployment request to propose production."
    fi
  fi
}

guard() {
  git fetch -q origin main
  [[ "$(git rev-parse origin/main)" == "$(git rev-parse HEAD^)" ]] || {
    echo "Infrastructure changed during deployment. Retry against main." >&2; exit 1;
  }
  [[ ! -e DEPLOYMENT_FREEZE ]] || { echo "Deployment freeze active" >&2; exit 1; }
}

# A newly opened PR can have no check runs yet. Require explicit success on this
# exact commit from GitHub Actions. GitHub also enforces the ruleset at merge.
merge_checked() {
  local head result deadline body
  head=$(git rev-parse HEAD)
  deadline=$((SECONDS + 600))
  while :; do
    result=$(gh api "repos/$repo/commits/$head/check-runs?check_name=stacks&filter=latest" \
      --jq '[.check_runs[] | select(.app.id == 15368 and .name == "stacks")] |
        if length == 0 then "pending" elif length != 1 then "ambiguous"
        else .[0].conclusion // "pending" end')
    case "$result" in
      success) break ;;
      pending)
        (( SECONDS < deadline )) || { echo "Timed out waiting for stacks on $head" >&2; exit 1; }
        sleep 5 ;;
      *) echo "stacks on $head returned $result. Leaving PR open." >&2; exit 1 ;;
    esac
  done
  guard
  body="Release: $release_url"
  if $automatic; then body+=$'\n\nCSK-Verify: inline'; fi
  gh pr merge "$branch" -R "$repo" --match-head-commit "$head" --squash --delete-branch --body "$body"
}

verify_live() {
  local env=$1 file="$1/$app/compose.yml"
  pin "$file"
  git diff --exit-code -- "$file" || { echo "Live pins differ from requested release" >&2; exit 1; }
  scripts/release/check-deployment.sh "$env" "$app"
  if [[ -x "scripts/smoke/$app" ]]; then "scripts/smoke/$app" "$env" "$version"; fi
}

[[ ! -e DEPLOYMENT_FREEZE ]] || { echo "Deployment freeze active" >&2; exit 1; }
staging_file="staging/$app/compose.yml"
if $continuing; then
  # Never write staging on a retry. verify_live below also checks the exact pins.
  git diff --exit-code "$GITHUB_SHA" HEAD -- "$staging_file" || {
    echo "Staging changed since verification. Stopping." >&2
    exit 1
  }
elif [ ! -f "$staging_file" ]; then
  notice "$app has no staging stack ($staging_file) yet; skipping staging."
else
  current="$("$scripts/pin-release.sh" --current "$staging_file" "$app")"
  if [ -n "$current" ] && ! "$scripts/version-newer.sh" "$version" "$current"; then
    notice "Staging runs $app $current; $version isn't newer, so staging stays."
  else
    pin "$staging_file"
    # Hub 0.5 rejects staging. Change the setting atomically with its first compatible image.
    if $automatic && [[ "$app" == csk-hub ]] && ! grep -q 'ENVIRONMENT: staging' "$staging_file"; then
      sed -i '/^    image:/i\    environment:\n      ENVIRONMENT: staging' "$staging_file"
    fi
    if git diff --quiet; then
      notice "$staging_file already pins $app $version."
    else
      branch="deploy-staging/$app-$version"
      {
        echo "Deploys [$app $version]($release_url) to staging (was ${current:-nothing}). $opened"
        echo
        review_instructions staging
      } >"$work/staging-body.md"
      if $dry_run; then
        note "Would push $branch, open \"Deploy $app $version to staging\":"
        git diff --stat
        cat "$work/staging-body.md"
        [[ -z "$review" ]] || exit 0
        git checkout -q -- .
      else
        git switch -q -C "$branch"
        created+=("$branch")
        git commit -qam "Deploy $app $version to staging" -m "Release: $release_url"
        guard
        git push -q -f origin "$branch"
        open_pr "$branch" "$work/staging-body.md" "Deploy $app $version to staging"
        if [[ -n "$review" ]]; then
          notice "Staging PR ready for manual review. No deployment performed."
          exit 0
        fi
        merge_checked
        note "Staging: $app ${current:-nothing} → $version."
        # The production PR starts from main as it is now, staging change included.
        git fetch -q origin main
        git switch -q --detach origin/main
      fi
    fi
  fi
fi

# ---- Production ---------------------------------------------------------------------------------
if $automatic && ! $dry_run; then verify_live staging; fi
$real || exit 0
file="production/$app/compose.yml"
if [ ! -f "$file" ]; then
  notice "$app has no production stack ($file) yet; nothing to propose."
  exit 0
fi
deployed=$("$scripts/pin-release.sh" --current "$file" "$app")
if [[ "$version" != "$deployed" ]]; then
  "$scripts/version-newer.sh" "$version" "$deployed" || { echo "Refusing production downgrade"; exit 1; }
fi
pin "$file"
if git diff --quiet; then
  if $automatic; then verify_live production; fi
  notice "$file already pins $app $version."
  exit 0
fi
[[ "$version" != "$deployed" ]] || { echo "Conflicting production digest"; exit 1; }
branch="deploy/$app-$version"
diff="$(git diff -U0 -- "$file" | grep -E '^[-+][^-+]' || true)"

# Variables the app added or removed between the version production runs and this one, read from
# the env example files in the app's repository at both tags (docs/releases.md). It reports; it
# never blocks the PR.
env_names() { # <repo> <tag>: every NAME= in the app's env examples, commented-out ones too
  local example
  for example in .env.example deploy/.env.example deploy/stack.env.example; do
    gh api "repos/$1/contents/$example?ref=$2" --jq .content 2>/dev/null | base64 -d 2>/dev/null |
      sed -nE 's/^#? ?(export )?([A-Z][A-Z0-9_]*)=.*/\2/p' || true
  done | sort -u
}
code_list() { sed '/^$/d' | awk -v q='`' '{ printf "%s%s%s%s", (NR > 1 ? ", " : ""), q, $0, q }'; }
app_repo="$(sed -nE 's#^https://github\.com/([^/]+/[^/]+)/releases/.*#\1#p' <<<"$release_url")"
deployed="$(sed -nE 's/^-.*:([0-9][^@]*)@sha256:.*/\1/p' <<<"$diff" | head -n 1)"
variables="Unknown: couldn't compare the app's env examples. Read the release notes."
if [ -n "$app_repo" ] && [ -n "$deployed" ]; then
  old_names="$(env_names "$app_repo" "v$deployed")"
  new_names="$(env_names "$app_repo" "v$version")"
  if [ -n "$old_names" ] || [ -n "$new_names" ]; then
    added="$(comm -13 <(printf '%s\n' "$old_names") <(printf '%s\n' "$new_names") | code_list)"
    removed="$(comm -23 <(printf '%s\n' "$old_names") <(printf '%s\n' "$new_names") | code_list)"
    if [ -z "$added" ] && [ -z "$removed" ]; then
      variables="No variable name changes in the app's env examples since v$deployed, the version production runs."
    else
      variables="**Changed** in the app's env examples since v$deployed, the version production runs."
      [ -n "$added" ] && variables="$variables Added: $added."
      [ -n "$removed" ] && variables="$variables Removed: $removed."
      variables="$variables Bring \`$file\`, its \`stack.env.example\` and the Portainer stack in line before merging; a removed variable leaves the stack only after this release is deployed."
    fi
  fi
fi

case "$migrations" in
  yes) migrations_note="**Yes.** This release adds database migrations. A revert won't undo them: read the release notes and have a backup before merging." ;;
  no) migrations_note="None." ;;
  *) migrations_note="Unknown: check the release notes." ;;
esac
{
  echo "Deploys [$app $version]($release_url). $opened"
  echo
  echo '```diff'
  echo "$diff"
  echo '```'
  echo
  if [[ -n "$review" ]]; then
    review_instructions production
  else
    echo "- **Migrations:** $migrations_note"
  fi
  echo "- **Variables:** $variables"
  echo "- **Configuration:** read the release notes for new or changed environment variables, and add them to the Portainer stack *before* merging."
  echo
  echo "Merging deploys on Portainer's next poll. See [deployment policy]($server/$repo/blob/main/docs/deployment-policy.md)."
} >"$work/production-body.md"

if $dry_run; then
  note "Would push $branch and open or update \"Deploy $app $version\":"
  cat "$work/production-body.md"
  exit 0
fi
git switch -q -C "$branch"
created+=("$branch")
git commit -qam "Deploy $app $version" -m "Release: $release_url"
if $continuing; then
  guard
  existing=$(gh pr list -R "$repo" --head "$branch" --base main --state open --json url -q '.[0].url // empty')
  if [[ -n "$existing" ]]; then
    notice "Keeping existing production PR $existing."
    exit 0
  fi
  # A retry must never replace operator commits on a production branch.
  git push -q --force-with-lease="refs/heads/$branch:" origin "$branch"
else
  git push -q -f origin "$branch"
fi
open_pr "$branch" "$work/production-body.md" "Deploy $app $version"

if [[ -n "$review" ]]; then
  notice "Production PR ready for manual review."
elif $automatic && [[ " ${ENABLED_APPS:-} " == *" $app "* ]]; then
  guard
  verify_live staging
  merge_checked
  git fetch -q origin main
  git switch -q --detach origin/main
  verify_live production
fi
