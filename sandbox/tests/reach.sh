#!/usr/bin/env bash
# Shows what the agent in the sandbox can reach and what it cannot, from inside turns that the waker
# started, with the real services of compose.yml. The stand-in takes the place of Claude Code, and one
# local container that of every host outside. The market data provider has a stand-in of its own.
#
# It builds three images and starts the stack's Postgres, ClickHouse and API, without Airflow. All of
# it is gone afterwards. Needs podman, its socket, and podman-compose.
set -euo pipefail
cd "$(dirname "$0")/../.."
if podman network exists poros-server || podman network exists poros-sandbox; then
  echo "FAILED: a stack is there already. Take it down first: this one has the same names"
  exit 1
fi
mkdir -p var
root=$(mktemp -d "$PWD/var/reach.XXXXXX")
env_file=$root/reach.env
read -ra podman_compose <<<"${PODMAN_COMPOSE:-podman-compose}"
compose() { "${podman_compose[@]}" --env-file "$env_file" -f compose.yml -f core/tests/stand_in/compose.yml -f sandbox/tests/compose.yml "$@"; }
clean() {
  code=$?
  if [ $code != 0 ]; then podman logs --tail 30 poros-server_waker_1 2>&1 || true; fi
  podman rm --force --ignore --time 0 poros-sandbox >/dev/null
  compose --profile thinking down --timeout 0 >/dev/null 2>&1 || true
  podman network rm --force poros-server poros-sandbox >/dev/null 2>&1 || true
  [ -n "${KEEP_IMAGES:-}" ] || podman rmi --ignore localhost/poros{,-gate,-sandbox}:reach >/dev/null 2>&1 || true
  # The stores' files belong to users of podman's own.
  podman unshare rm -rf "$root" 2>/dev/null || rm -rf "$root"
  exit $code
}
trap clean EXIT

# Two invented seats, in a folder of their own and not in the repository's. The probe waits in the first one's permanent folder.
mkdir "$root"/{seats,hosts}
probes=$root/thinking/seats/steady/permanent
mkdir -p "$probes"
cp sandbox/tests/probe.py "$probes/"
seat() { printf 'model: %s\neffort: %s\nresume: %s\nprompt: |\n  You are %s.\n' "$2" "$3" "$4" "$1" >"$root/seats/$1.yaml"; }
seat steady model-a low true
seat fresh model-b max false
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=api.anthropic.com \
  -addext subjectAltName=DNS:api.anthropic.com -keyout "$root/hosts/key.pem" -out "$root/hosts/certificate.pem" 2>/dev/null
socket=$(podman info --format '{{.Host.RemoteSocket.Path}}')
secret() { openssl rand -hex 32; }
clickhouse_password=$(secret)
cat >"$env_file" <<ENV
POROS_ROOT=$root
POROS_PODMAN_SOCKET=${socket#unix://}
POROS_IMAGE=localhost/poros:reach
POROS_GATE_IMAGE=localhost/poros-gate:reach
POROS_SANDBOX_IMAGE=localhost/poros-sandbox:reach
POROS_DATABASE_PASSWORD=$(secret)
POROS_CLICKHOUSE_PASSWORD=$(secret)
AIRFLOW_DATABASE_PASSWORD=$(secret)
AIRFLOW_ADMIN_PASSWORD=$(secret)
AIRFLOW_SECRET_KEY=$(secret)
EODHD_API_KEY=not-a-real-key
EODHD_BASE_URL=http://eodhd:8000/api
POROS_LOOKUP_UNITS_A_DAY=10
POROS_API_TOKEN=$(secret)
POROS_PAGES_SECRET_KEY=$(secret)
POROS_PAGES_PORT=18091
POROS_SANDBOX_CLICKHOUSE_PASSWORD=$clickhouse_password
POROS_SANDBOX_CLICKHOUSE_PASSWORD_SHA256=$(printf %s "$clickhouse_password" | openssl dgst -sha256 -r | cut -d' ' -f1)
CLAUDE_CODE_OAUTH_TOKEN=invented-$(secret)
POROS_SEATS_DIR=$root/seats
POROS_WAKER_TURNS_A_DAY=20
POROS_WAKER_TURN_SECONDS=30
POROS_WAKER_TURN_STEPS=9
ENV

[ -n "${SKIP_BUILD:-}" ] || {
  podman build --quiet --tag localhost/poros:reach core &
  podman build --quiet --tag localhost/poros-gate:reach --file sandbox/gate/Containerfile sandbox &
  podman build --quiet --tag localhost/poros-sandbox:reach --target stand-in sandbox &
  for job in $(jobs -p); do wait "$job"; done
} >/dev/null
PODMAN_COMPOSE="${podman_compose[*]}" python3 sandbox/tests/reach.py "$env_file"
