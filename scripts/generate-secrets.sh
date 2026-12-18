#!/usr/bin/env bash
# Writes .secrets/<stack>.env for every stack, ready for Portainer's "Load variables from .env file".
#
#   scripts/generate-secrets.sh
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
# Needs bash and openssl. Never commit .secrets/: it's gitignored.

set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/.secrets"
umask 077
mkdir -p "$out"

# Stack name, its folder, and its database (- for none).
stacks="
csk-hub production/csk-hub csk_hub
csk-bookie production/csk-bookie csk_bookie
klokkylen production/klokkylen csk_klokkylen
utantill production/utantill csk_utantill
chalmers-sangkor production/chalmers-sangkor csk_sangkor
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

databases=""
storage_buckets=""
new_vapid=""

# An app's entry in the storage stack's current STORAGE_BUCKETS, or nothing.
old_bucket() { value "$out/storage.env" STORAGE_BUCKETS | tr ' ' '\n' | grep "^$1," || true; }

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
  local stack="$1" dir="$2" file="$out/$1.env" example="$root/$2/stack.env.example" tmp line key default old new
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
    case "$stack/$key" in
      postgres/DATABASES) new="$databases" ;;
      storage/STORAGE_BUCKETS) new="$storage_buckets" ;;
      *)
        if [ -n "$old" ]; then new="$old"
        elif [ -n "$default" ]; then new="$default"
        else
          new="$(fill "$stack" "$key")"
          [ -n "$new" ] && generated="$generated $key"
        fi
        ;;
    esac
    if [ "$key" = DATABASES ] || [ "$key" = STORAGE_BUCKETS ]; then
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
    echo "  $stack: unchanged"
  else
    if [ -f "$file" ]; then cp -p "$file" "$file.$(date +%Y%m%d%H%M%S).bak"; fi
    mv "$tmp" "$file"
    echo "  $stack: written"
    [ -n "$generated" ] && echo "      generated:$generated"
    [ -n "$derived_changed" ] && echo "      rebuilt from the app files:$derived_changed"
    [ -n "$dropped" ] && echo "      dropped (no longer in the example):$dropped"
  fi
  [ -n "$empty" ] && echo "      still empty:$empty"
  return 0
}

echo "Writing $out/"

# csk-hub's VAPID pair is built into its web image, so it's generated only when both halves are
# missing, never replaced.
hub="$out/csk-hub.env"
hub_public="$(value "$hub" VAPID_PUBLIC_KEY)"
hub_private="$(value "$hub" VAPID_PRIVATE_KEY)"
if [ -z "$hub_public" ] && [ -z "$hub_private" ]; then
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
  owner="$(value "$out/$stack.env" POSTGRES_PASSWORD)"
  app="$(value "$out/$stack.env" POSTGRES_APP_PASSWORD)"
  databases="$databases $db,$owner${app:+,$app}"
done <<EOF
$stacks
EOF
databases="${databases# }"

# Buckets: each app's key comes from its own stack.

# Sångkör's CORS origins: the ones already in its entry (such as a temporary host's and the final
# one), plus https://<PUBLIC_HOST> if it's missing.
sangkor="$out/chalmers-sangkor.env"
origins="$(old_bucket chalmers-sangkor | cut -d, -f4- -s | tr ',' ' ')"
host_origin="https://$(value "$sangkor" PUBLIC_HOST)"
case " $origins " in *" $host_origin "*) ;; *) origins="$origins $host_origin" ;; esac
origins="$(echo "$origins" | awk '{ $1 = $1; gsub(/ /, ","); print }')"
storage_buckets="chalmers-sangkor,$(value "$sangkor" S3_ACCESS_KEY_ID),$(value "$sangkor" S3_SECRET_ACCESS_KEY),$origins"
utantill="$out/utantill.env"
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
