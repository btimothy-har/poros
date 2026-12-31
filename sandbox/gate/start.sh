#!/bin/sh
# Writes what the gate alone knows into its temporary folder, and starts Squid.
set -eu
umask 077

usable() { # <name> <value>: it goes into a line of Squid's settings, so it may not hold a quote
  case $2 in
    '' | *[!A-Za-z0-9._~+/=-]*)
      echo "gate: $1 is missing, or has other signs than letters, digits and ._~+/=-" >&2
      exit 1
      ;;
  esac
}

usable POROS_SANDBOX_CLICKHOUSE_PASSWORD "${POROS_SANDBOX_CLICKHOUSE_PASSWORD:-}"
login=$(printf 'sandbox:%s' "$POROS_SANDBOX_CLICKHOUSE_PASSWORD" | base64 | tr -d '\n')
mkdir -p /tmp/gate
{
  # Whatever login the agent sends is dropped, and the gate's own is put in its place.
  for header in Authorization X-ClickHouse-User X-ClickHouse-Key; do
    echo "request_header_access $header deny a_price"
  done
  echo "request_header_add Authorization \"Basic $login\" a_price"

  if [ "${POROS_GATE_HOLDS_LOGIN:-}" = on ]; then
    usable CLAUDE_CODE_OAUTH_TOKEN "${CLAUDE_CODE_OAUTH_TOKEN:-}"
    # A second door, which leads to the model's host alone, and always with this login. No tunnel goes
    # there, by this door or the other: through one, the agent could use somebody else's login.
    echo "http_port 8080 accel defaultsite=api.anthropic.com name=with_login"
    echo "acl with_login myportname with_login"
    echo "acl a_model_call all-of with_login !CONNECT"
    # The program names the gate as its Host, and the model's host refuses any name but its own.
    echo "cache_peer api.anthropic.com parent 443 0 no-query no-digest originserver name=model forceddomain=api.anthropic.com tls tls-cafile=/etc/ssl/certs/ca-certificates.crt"
    echo "cache_peer_access model allow with_login"
    echo "cache_peer_access model deny all"
    echo "never_direct allow with_login"
    for header in Authorization X-Api-Key; do
      echo "request_header_access $header deny with_login"
    done
    echo "request_header_add Authorization \"Bearer $CLAUDE_CODE_OAUTH_TOKEN\" with_login"
  else
    echo "acl a_model_call all-of CONNECT to_model port_model"
  fi
} >/tmp/gate/logins.conf

exec squid -N -f /etc/gate/squid.conf
