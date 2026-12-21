#!/usr/bin/env bash
# Writes .secrets/<stack>.env for every stack, ready for scripts/csk secrets encrypt.
#
#   scripts/generate-secrets.sh            production: .secrets/<stack>.env
#   scripts/generate-secrets.sh --dev      shared dev: .secrets/<stack>-dev.env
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
# of the examples' production defaults. TRUSTED_PROXIES must equal production's (the same Traefik
# network) and is copied from .secrets/<app>.env, so run it for production first.
#
# Needs bash and openssl. Never commit .secrets/: it's gitignored.

set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/.secrets"
environment=production
suffix=""
case "${1:-}" in
  "") ;;
  --staging | --dev) environment="${1#--}"; suffix="-$environment" ;;
  *) echo "Usage: $0 [--staging|--dev]" >&2; exit 2 ;;
esac
env_file() { printf '%s/%s%s.env' "$out" "$1" "$suffix"; }
# Compare with committed SOPS values before writing or generating anything.
python3 "$root/scripts/csk" secrets verify "$environment"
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

browser_uploads() { [ "$1" = chalmers-sangkor ] || [ "$1" = klokkylen ]; }

# Override production defaults for staging and shared dev.
preview_default() {
  local stack="$1" key="$2" domain=chalmerssangkor.se
  if [ "$environment" = dev ] && [ "$key" = S3_ENDPOINT ] && ! browser_uploads "$stack"; then
    echo http://csk-dev-garage:3900; return
  fi
  case "$key" in
    DATABASE_NETWORK) echo "csk-$environment-database"; return ;;
  esac
  case "$stack/$key" in
    csk-hub/PUBLIC_HOST) echo "$environment-portal.$domain" ;;
    csk-bookie/PUBLIC_HOST) echo "$environment-bookie.$domain" ;;
    klokkylen/PUBLIC_HOST) echo "$environment-klokkylen.$domain" ;;
    utantill/PUBLIC_HOST) echo "$environment-utantill.$domain" ;;
    chalmers-sangkor/PUBLIC_HOST) echo "$environment.$domain" ;;
    storage/S3_HOST) echo "$environment-s3.$domain" ;;
    postgres/POSTGRES_VOLUME) echo "csk-$environment-postgres-data" ;;
    */TRAEFIK_ROUTER) echo "$stack$suffix" ;;
    */S3_ENDPOINT) echo "https://$environment-s3.$domain" ;;
    */HUB_ISSUER | */*_HUB_ISSUER) echo "https://$environment-portal.$domain/api/auth" ;;
    chalmers-sangkor/BOOKIE_URL) echo "https://$environment-bookie.$domain" ;;
    csk-bookie/CHOIR_WEBSITE_URL) echo "https://$environment.$domain" ;;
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
      *) continue ;;
    esac
    key="${line%%=*}"
    default="${line#*=}"
    old="$(value "$file" "$key")"
    # The original Garage stack used its internal alias as the unused S3_HOST.
    if [ "$environment/$stack/$key/$old" = dev/storage/S3_HOST/csk-dev-garage ]; then old=""; fi
    # Migrate only the former Klokkylen dev default. Preserve custom endpoints.
    if [ "$environment/$stack/$key/$old" = dev/klokkylen/S3_ENDPOINT/http://csk-dev-garage:3900 ]; then old=""; fi
    staged=""
    [ -n "$suffix" ] && staged="$(preview_default "$stack" "$key")"
    case "$stack/$key" in
      postgres/DATABASES) new="$databases" ;;
      storage/STORAGE_BUCKETS) new="$storage_buckets" ;;
      */TRUSTED_PROXIES) if [ -n "$suffix" ] && [ -z "$old" ]; then new="$(value "$out/$stack.env" "$key")"; else new="$old"; fi ;;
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

echo "Writing $out/*$suffix.env"

# csk-hub's VAPID pair: generated only when both halves are missing, never replaced, since a new
# pair stops every existing push subscription.
hub="$(env_file csk-hub)"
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
  owner="$(value "$(env_file "$stack")" POSTGRES_PASSWORD)"
  app="$(value "$(env_file "$stack")" POSTGRES_APP_PASSWORD)"
  databases="$databases $db,$owner${app:+,$app}"

  file="$(env_file "$stack")"
  bucket="$stack,$(value "$file" S3_ACCESS_KEY_ID),$(value "$file" S3_SECRET_ACCESS_KEY)"
  if browser_uploads "$stack"; then
    bucket="$bucket,https://$(value "$file" PUBLIC_HOST)"
  fi
  storage_buckets="$storage_buckets $bucket"
done <<EOF
$stacks
EOF
storage_buckets="${storage_buckets# }"
databases="${databases# }"

render postgres infrastructure/postgres
render storage infrastructure/storage

cat <<EOF

Fill in what's still empty by hand: each stack.env.example says where each value comes from, and
docs/credentials.md says where each account comes from.
Run scripts/csk secrets encrypt $environment, review, commit and push, then use Portainer plan/apply (docs/secrets-cli.md).
EOF
