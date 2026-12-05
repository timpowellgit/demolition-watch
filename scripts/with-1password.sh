#!/usr/bin/env bash
set -euo pipefail
if [[ "$#" -lt 2 || -z "${DW_OP_ACCOUNT:-}" ]]; then
  echo 'usage: DW_OP_ACCOUNT=<personal-account-id> scripts/with-1password.sh runtime|migrations|cloudflare|cloudflare-bootstrap command [args...]' >&2
  exit 2
fi
if [[ -n "${OP_SERVICE_ACCOUNT_TOKEN:-}" || -n "${OP_CONNECT_TOKEN:-}" ]]; then
  echo 'Local runs require the explicitly selected personal account, not an inherited automation token.' >&2
  exit 2
fi
profile="$1"
shift
case "$profile" in
  runtime) required=APP_DATABASE_URL ;;
  migrations) required=DATABASE_URL ;;
  cloudflare) required=CLOUDFLARE_API_TOKEN ;;
  cloudflare-bootstrap) required=CLOUDFLARE_BOOTSTRAP_API_TOKEN ;;
  *) echo 'Unknown secret profile' >&2; exit 2 ;;
esac
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec op --account "$DW_OP_ACCOUNT" run --env-file="$script_dir/../config/onepassword.$profile.env" -- \
  bash -c 'name="$1"; shift; [[ -n "${!name:-}" ]] || { echo "Missing $name in personal 1Password" >&2; exit 2; }; exec "$@"' _ "$required" "$@"
