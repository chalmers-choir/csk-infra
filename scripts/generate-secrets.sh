#!/usr/bin/env bash
# Writes .secrets/<stack>.env for every stack, ready for Portainer's "Load variables from .env file".
#
#   scripts/generate-secrets.sh            production: .secrets/<stack>.env
#   scripts/generate-secrets.sh --staging  staging: .secrets/<stack>-staging.env (docs/staging.md)
#
# Each file follows its stack's stack.env.example. A value already in .secrets/<stack>.env is kept,
# so running it again changes nothing and never replaces a password that's in use. Empty values
# are filled in:
#   - random secrets (database passwords, auth secrets, Garage and S3 keys, csk-hub's VAPID pair)
#     are generated;
#   - the postgres stack's DATABASES and the storage stack's STORAGE_BUCKETS are always rebuilt
#     from the app files, so the passwords and keys match on both sides;
#   - everything that comes from elsewhere (Hub sign-in clients, Mollie, SMTP, TRUSTED_PROXIES) is
#     left empty and listed at the end.
# Variables that are no longer in a stack's example are dropped; the old file is kept as a .bak.
#
# Staging generates its own value for every secret and fills in staging's hosts and names instead
# of the examples' production defaults. Two values must equal production's and are copied from
# .secrets/csk-hub.env, so run it for production first: csk-hub's VAPID pair (built into the web
# image both environments run) and TRUSTED_PROXIES (the same Traefik network).
#
# Needs bash and openssl. Never commit .secrets/: it's gitignored.

set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/.secrets"
staging=false
case "${1:-}" in
  "") ;;
  --staging) staging=true ;;
  *) echo "Usage: $0 [--staging]" >&2; exit 2 ;;
esac
# Each stack's file: .secrets/<stack>.env, or .secrets/<stack>-staging.env, the staging stack's name.
suffix=""
$staging && suffix="-staging"
env_file() { printf '%s/%s%s.env' "$out" "$1" "$suffix"; }
umask 077
mkdir -p "$out"

# Stack name, its folder, and its database (- for none).
stacks="
csk-hub base/csk-hub csk_hub
csk-bookie base/csk-bookie csk_bookie
klokkylen base/klokkylen csk_klokkylen
utantill base/utantill csk_utantill
chalmers-sangkor base/chalmers-sangkor csk_sangkor
postgres infrastructure/postgres -
storage infrastructure/storage -
"

hex32() { openssl rand -hex 32; }
base64_32() { openssl rand -base64 32; }
s3_key_id() { printf 'GK%s' "$(openssl rand -hex 12)"; }
base64url() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }

# A web-push (VAPID) key pair: the uncompressed P-256 public key and the raw private key.
vapid_pair() {
  local pem
  pem="$(mktemp)"
  openssl ecparam -name prime256v1 -genkey -noout -out "$pem" 2>/dev/null
  printf '%s %s' \
    "$(openssl ec -in "$pem" -pubout -outform DER 2>/dev/null | tail -c 65 | base64url)" \
    "$(openssl ec -in "$pem" -outform DER 2>/dev/null | tail -c +8 | head -c 32 | base64url)"
  rm -f "$pem"
}

# The value of $2 in env file $1, or nothing.
value() { [ -f "$1" ] && sed -n "s/^$2=//p" "$1" | tail -n 1 || true; }

die() { echo "✖ $*" >&2; exit 1; }

# Staging's value for a variable whose example default (or emptiness) is production's, or nothing.
staging_default() {
  local stack="$1" key="$2" domain=chalmerssangkor.se
  case "$key" in
    DATABASE_NETWORK) echo csk-staging-database; return ;;
  esac
  case "$stack/$key" in
    csk-hub/PUBLIC_HOST) echo "staging-portal.$domain" ;;
    csk-bookie/PUBLIC_HOST) echo "staging-bookie.$domain" ;;
    klokkylen/PUBLIC_HOST) echo "staging-klokkylen.$domain" ;;
    utantill/PUBLIC_HOST) echo "staging-utantill.$domain" ;;
    chalmers-sangkor/PUBLIC_HOST) echo "staging.$domain" ;;
    storage/S3_HOST) echo "staging-s3.$domain" ;;
    postgres/POSTGRES_VOLUME) echo csk-staging-postgres-data ;;
    */TRAEFIK_ROUTER) echo "$stack-staging" ;;
    */S3_ENDPOINT) echo "https://staging-s3.$domain" ;;
    chalmers-sangkor/HUB_ISSUER) echo "https://staging-portal.$domain/api/auth" ;;
    chalmers-sangkor/BOOKIE_URL) echo "https://staging-bookie.$domain" ;;
    csk-bookie/CHOIR_WEBSITE_URL) echo "https://staging.$domain" ;;
  esac
}

databases=""
storage_buckets=""
new_vapid=""

# An app's entry in the storage stack's current STORAGE_BUCKETS, or nothing.
old_bucket() { value "$(env_file storage)" STORAGE_BUCKETS | tr ' ' '\n' | grep "^$1," || true; }

# What to put in an empty variable: a generated secret, a derived value, or nothing.
fill() {
  local stack="$1" key="$2" bucket
  # Utantill's bucket key was generated here before its stack had one: adopt it, don't replace it.
  case "$stack/$key" in
    utantill/S3_ACCESS_KEY_ID | utantill/S3_SECRET_ACCESS_KEY)
      bucket="$(old_bucket utantill)"
      if [ -n "$bucket" ]; then
        if [ "$key" = S3_ACCESS_KEY_ID ]; then echo "$bucket" | cut -d, -f2; else echo "$bucket" | cut -d, -f3; fi
        return
      fi
      ;;
  esac
  case "$key" in
    POSTGRES_PASSWORD | POSTGRES_APP_PASSWORD | POSTGRES_ADMIN_PASSWORD | BETTER_AUTH_SECRET | GARAGE_RPC_SECRET | S3_SECRET_ACCESS_KEY) hex32 ;;
    GARAGE_ADMIN_TOKEN | KLOKKYLEN_COOKIE_SECRET | KLOKKYLEN_HUB_TOKEN_KEY) base64_32 ;;
    S3_ACCESS_KEY_ID) s3_key_id ;;
    VAPID_PUBLIC_KEY) printf '%s' "${new_vapid% *}" ;;
    VAPID_PRIVATE_KEY) printf '%s' "${new_vapid#* }" ;;
  esac
}

# Writes .secrets/<stack>.env from the stack's example, keeping existing values.
render() {
  local stack="$1" dir="$2" file example="$root/$2/stack.env.example" tmp line key default old new staged
  file="$(env_file "$1")"
  [ -f "$example" ] || die "$example is missing"
  tmp="$(mktemp)"
  generated="" derived_changed="" empty=""

  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      [A-Z]*=*) ;;
      *) printf '%s\n' "$line" >>"$tmp"; continue ;;
    esac
    key="${line%%=*}"
    default="${line#*=}"
    old="$(value "$file" "$key")"
    staged=""
    $staging && staged="$(staging_default "$stack" "$key")"
    case "$stack/$key" in
      postgres/DATABASES) new="$databases" ;;
      storage/STORAGE_BUCKETS) new="$storage_buckets" ;;
      csk-hub/VAPID_PUBLIC_KEY | csk-hub/VAPID_PRIVATE_KEY) if $staging; then new="$(value "$out/csk-hub.env" "$key")"; else new="${old:-$(fill "$stack" "$key")}"; [ -z "$old" ] && generated="$generated $key"; fi ;;
      */TRUSTED_PROXIES) if $staging && [ -z "$old" ]; then new="$(value "$out/$stack.env" "$key")"; else new="$old"; fi ;;
      *)
        if [ -n "$old" ]; then new="$old"
        elif [ -n "$staged" ]; then new="$staged"
        elif [ -n "$default" ]; then new="$default"
        else
          new="$(fill "$stack" "$key")"
          [ -n "$new" ] && generated="$generated $key"
        fi
        ;;
    esac
    if [ "$key" = DATABASES ] || [ "$key" = STORAGE_BUCKETS ] || { $staging && [ "${key#VAPID_}" != "$key" ]; }; then
      [ -n "$old" ] && [ "$old" != "$new" ] && derived_changed="$derived_changed $key"
    fi
    [ -z "$new" ] && empty="$empty $key"
    printf '%s=%s\n' "$key" "$new" >>"$tmp"
  done <"$example"

  local dropped=""
  if [ -f "$file" ]; then
    while read -r key; do
      grep -q "^$key=" "$tmp" || dropped="$dropped $key"
    done < <(sed -n 's/^\([A-Z][A-Z0-9_]*\)=.*/\1/p' "$file")
  fi

  if [ -f "$file" ] && cmp -s "$tmp" "$file"; then
    rm -f "$tmp"
    echo "  $stack$suffix: unchanged"
  else
    if [ -f "$file" ]; then cp -p "$file" "$file.$(date +%Y%m%d%H%M%S).bak"; fi
    mv "$tmp" "$file"
    echo "  $stack$suffix: written"
    [ -n "$generated" ] && echo "      generated:$generated"
    [ -n "$derived_changed" ] && echo "      rebuilt from the app files:$derived_changed"
    [ -n "$dropped" ] && echo "      dropped (no longer in the example):$dropped"
  fi
  [ -n "$empty" ] && echo "      still empty:$empty"
  return 0
}

if $staging; then echo "Writing $out/*-staging.env"; else echo "Writing $out/"; fi

# csk-hub's VAPID pair is built into its web image, so it's generated only when both halves are
# missing, never replaced. Staging copies production's.
hub="$out/csk-hub.env"
hub_public="$(value "$hub" VAPID_PUBLIC_KEY)"
hub_private="$(value "$hub" VAPID_PRIVATE_KEY)"
if $staging; then
  [ -n "$hub_public" ] && [ -n "$hub_private" ] || die "$hub has no VAPID key pair for staging to copy. Run $0 without --staging first."
elif [ -z "$hub_public" ] && [ -z "$hub_private" ]; then
  new_vapid="$(vapid_pair)"
elif [ -z "$hub_public" ] || [ -z "$hub_private" ]; then
  die "$hub has only half of the VAPID key pair. Restore the other half, or remove both to generate a new pair."
fi

# The apps first: DATABASES and STORAGE_BUCKETS are built from their files.
while read -r stack dir db; do
  if [ -n "$stack" ] && [ "$db" != - ]; then render "$stack" "$dir"; fi
done <<EOF
$stacks
EOF

while read -r stack dir db; do
  if [ -z "$stack" ] || [ "$db" = - ]; then continue; fi
  owner="$(value "$(env_file "$stack")" POSTGRES_PASSWORD)"
  app="$(value "$(env_file "$stack")" POSTGRES_APP_PASSWORD)"
  databases="$databases $db,$owner${app:+,$app}"
done <<EOF
$stacks
EOF
databases="${databases# }"

# Buckets: each app's key comes from its own stack.

# Sångkör's CORS origins: the ones already in its entry (such as a temporary host's and the final
# one), plus https://<PUBLIC_HOST> if it's missing.
sangkor="$(env_file chalmers-sangkor)"
origins="$(old_bucket chalmers-sangkor | cut -d, -f4- -s | tr ',' ' ')"
host_origin="https://$(value "$sangkor" PUBLIC_HOST)"
case " $origins " in *" $host_origin "*) ;; *) origins="$origins $host_origin" ;; esac
origins="$(echo "$origins" | awk '{ $1 = $1; gsub(/ /, ","); print }')"
storage_buckets="chalmers-sangkor,$(value "$sangkor" S3_ACCESS_KEY_ID),$(value "$sangkor" S3_SECRET_ACCESS_KEY),$origins"
utantill="$(env_file utantill)"
storage_buckets="$storage_buckets utantill,$(value "$utantill" S3_ACCESS_KEY_ID),$(value "$utantill" S3_SECRET_ACCESS_KEY)"

render postgres infrastructure/postgres
render storage infrastructure/storage

if [ -n "$new_vapid" ]; then
  cat <<EOF

csk-hub got a new VAPID key pair. Its web image has the public key built in, so before deploying:
  gh variable set VAPID_PUBLIC_KEY -R liamcco/csk-hub --body '${new_vapid% *}'
then release csk-hub, so the new image carries the same key.
EOF
fi

cat <<EOF

Fill in what's still empty by hand: each stack.env.example says where each value comes from, and
docs/credentials.md says where each account comes from. Keep a copy in the password manager.
EOF
