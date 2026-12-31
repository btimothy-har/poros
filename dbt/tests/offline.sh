#!/usr/bin/env bash
# Shows that the dbt image builds the models with nothing but ClickHouse in reach:
#   offline.sh <image>
# It runs the image on a network without a way out, beside a ClickHouse of its own that is gone
# afterwards. Without its driver the same run has to fail, or the network was not cut off.
set -euo pipefail
image=$1
cd "$(dirname "$0")/../.."
name=poros-dbt-offline-$$
clickhouse=$(sed -n 's/^ *image: \(.*clickhouse-server.*\)/\1/p' compose.stores.yml)

trap 'podman rm --force --volumes "$name" >/dev/null; podman network rm --force "$name" >/dev/null' EXIT
podman network create --internal "$name" >/dev/null
podman run --detach --name "$name" --network "$name" \
  --env CLICKHOUSE_USER=poros --env CLICKHOUSE_PASSWORD=poros --env CLICKHOUSE_DB=poros \
  "$clickhouse" >/dev/null

query() {
  podman exec --interactive "$name" clickhouse-client --user poros --password poros --database poros \
    --param_eodhd_raw eodhd_raw --param_reference reference
}
dbt() {
  podman run --rm --network "$name" \
    --env POROS_CLICKHOUSE_URL="http://poros:poros@$name:8123/poros" "$@"
}

# Over TCP: while it initialises, ClickHouse answers on its own address only and then restarts.
for _ in $(seq 60); do
  podman exec "$name" wget -q -O /dev/null "http://$name:8123/ping" 2>/dev/null && break
  sleep 1
done
query <<<'CREATE DATABASE eodhd_raw'
query <<<'CREATE DATABASE reference'
for file in core/poros/warehouse/raw/tables/*.sql; do query <"$file"; done
query <<'SQL'
INSERT INTO eodhd_raw.daily_prices (session, arrived_at, code, date, open, high, low, close, volume)
  VALUES ('2026-03-02', '2026-03-03 01:30:00', 'AAA', '2026-03-02', 12.3, 12.5, 12.25, 12.34, 100);
INSERT INTO reference.security_codes VALUES ('AAA', 1, '2026-01-01 00:00:00', '2200-01-01 00:00:00');
INSERT INTO reference.universe_members VALUES ('sp-500', 1, '1957-03-04', '2200-01-01');
SQL

if output=$(dbt --env XDG_CACHE_HOME=/tmp/empty "$image" 2>&1); then
  echo "FAILED: without its driver dbt should not run, so it fetched one"
  exit 1
fi
# So a failed download reads, however the network is missing. ClickHouse's errors read otherwise.
grep -q 'HTTP error: io: ' <<<"$output" || { echo "FAILED, for another reason: $output"; exit 1; }

dbt "$image"
rows=$(query <<<'SELECT count() FROM market_data.daily_prices')
[ "$rows" = 1 ] || { echo "FAILED: $rows rows in the model, not 1"; exit 1; }
# As the model's DAG starts it, without a token: the same, and it ends as dbt does.
dbt --entrypoint python "$image" /opt/reported_build.py daily_prices
if dbt --entrypoint python --env XDG_CACHE_HOME=/tmp/empty "$image" /opt/reported_build.py daily_prices >/dev/null 2>&1; then
  echo "FAILED: a build that failed was reported as a good one"
  exit 1
fi
echo "ok: the model was built with nothing but ClickHouse in reach"
