#!/bin/sh
# Container start step for the frontend: writes js/config.js from environment variables, then runs the
# command given as arguments (the Dockerfile passes `caddy run ...`). Without arguments it only writes.
#
#   API_URL                    https origin of the backend, no path, no trailing slash
#   SUPABASE_URL               https origin of the Supabase project, same rules
#   SUPABASE_PUBLISHABLE_KEY   browser-safe key; a server secret key (sb_secret_...) is refused
#   ALLOW_INSECURE_LOCAL=1     also accept http://127.0.0.1 and http://localhost (local testing only)
#   CONFIG_OUT                 output file, default /srv/js/config.js
#
# A missing or malformed value stops the container. Messages name the variable, never its value.
set -eu

out="${CONFIG_OUT:-/srv/js/config.js}"
nl='
'
cr=$(printf '\r')

fail() {
  echo "write-config: $1" >&2
  exit 1
}

single_line() {
  case "$1" in
    *"$nl"* | *"$cr"*) return 1 ;;
  esac
  return 0
}

check_url() {
  name="$1"
  eval "value=\${$name:-}"
  [ -n "$value" ] || fail "$name is missing or empty"
  single_line "$value" || fail "$name must be a single line"
  if printf '%s\n' "$value" | grep -Eq '^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$'; then
    return 0
  fi
  if [ "${ALLOW_INSECURE_LOCAL:-}" = "1" ] &&
    printf '%s\n' "$value" | grep -Eq '^http://(127\.0\.0\.1|localhost)(:[0-9]{1,5})?$'; then
    return 0
  fi
  fail "$name must be an https origin: scheme, host and optional port, with no path or trailing slash"
}

check_key() {
  name="$1"
  eval "value=\${$name:-}"
  [ -n "$value" ] || fail "$name is missing or empty"
  single_line "$value" || fail "$name must be a single line"
  case "$value" in
    sb_secret_*) fail "$name holds a server secret key; use the publishable key" ;;
  esac
  [ "${#value}" -le 512 ] || fail "$name is longer than 512 characters"
  printf '%s\n' "$value" | grep -Eq '^[A-Za-z0-9_.-]+$' ||
    fail "$name may contain only letters, digits, '_', '.' and '-'"
}

check_url API_URL
check_url SUPABASE_URL
check_key SUPABASE_PUBLISHABLE_KEY

dir=$(dirname "$out")
[ -d "$dir" ] || fail "output directory for CONFIG_OUT does not exist"
tmp="$out.tmp.$$"
trap 'rm -f "$tmp"' EXIT
{
  echo "// Generated at container start by deploy/write-config.sh. Do not edit."
  echo "export const config = {"
  printf '  apiUrl: "%s",\n' "$API_URL"
  printf '  supabaseUrl: "%s",\n' "$SUPABASE_URL"
  printf '  supabasePublishableKey: "%s",\n' "$SUPABASE_PUBLISHABLE_KEY"
  echo "};"
} >"$tmp" || fail "could not write the config file"
mv -f "$tmp" "$out" || fail "could not move the config file into place"
trap - EXIT

if [ "$#" -gt 0 ]; then
  exec "$@"
fi
