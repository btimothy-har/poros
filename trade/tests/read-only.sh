#!/usr/bin/env bash
# Shows that the engine's ClickHouse user, as compose.yml gives it to the stack, reads the models and
# can do nothing else, and that nobody can be that user while no password is set.
# It starts two ClickHouses of its own, which are gone afterwards.
set -euo pipefail
cd "$(dirname "$0")/../.."
open=poros-engine-user-$$ locked=poros-engine-user-$$-locked
image=$(sed -n 's/^ *image: \(.*clickhouse-server.*\)/\1/p' compose.yml)
# What compose.yml says when there is no password.
no_password=$(sed -n 's/.*PASSWORD_SHA256:-\([0-9a-f]*\)}$/\1/p' compose.yml)
[ ${#no_password} = 64 ] || { echo "FAILED: compose.yml has no hash for a missing password"; exit 1; }
password=invented

trap 'podman rm --force --volumes --ignore "$open" "$locked" >/dev/null' EXIT
start() {
  podman run --detach --name "$1" --volume ./clickhouse/engine.xml:/etc/clickhouse-server/users.d/engine.xml:ro \
    --env CLICKHOUSE_USER=poros --env CLICKHOUSE_PASSWORD=poros --env CLICKHOUSE_DB=poros \
    --env POROS_ENGINE_CLICKHOUSE_PASSWORD_SHA256="$2" "$image" >/dev/null
}
start "$open" "$(printf %s "$password" | openssl dgst -sha256 -r | cut -d' ' -f1)"
start "$locked" "$no_password"

ask() { podman exec "$1" clickhouse-client --host "$1" --user "$2" --password "$3" --query "$4" 2>&1; }
for name in "$open" "$locked"; do
  # By its name and not on its own address: while it initialises, it answers there only and restarts.
  for _ in $(seq 60); do
    ask "$name" poros poros 'SELECT 1' >/dev/null && break
    sleep 0.5
  done
  ask "$name" poros poros 'SELECT 1' >/dev/null || { echo "FAILED: ClickHouse did not start"; exit 1; }
done

refused() { # <what> <the error's name> <container> <password> <query>
  local said
  if said=$(ask "$3" engine "$4" "$5"); then echo "FAILED: $1 was not refused"; exit 1; fi
  grep -q "$2" <<<"$said" || { echo "FAILED: $1 was refused for another reason: $said"; exit 1; }
  echo "refused, as it has to be: $1"
}
ask "$open" poros poros 'CREATE DATABASE market_data'
ask "$open" poros poros 'CREATE TABLE market_data.daily_prices (open Decimal(38, 18)) ORDER BY open'
ask "$open" poros poros 'INSERT INTO market_data.daily_prices VALUES (1.5)'
ask "$open" poros poros 'CREATE TABLE poros.other (open Decimal(38, 18)) ORDER BY open'

[ "$(ask "$open" engine "$password" 'SELECT open FROM market_data.daily_prices')" = 1.5 ] ||
  { echo "FAILED: the engine's user cannot read the prices"; exit 1; }
refused "a write" ACCESS_DENIED "$open" "$password" 'INSERT INTO market_data.daily_prices VALUES (2)'
refused "a new table" ACCESS_DENIED "$open" "$password" 'CREATE TABLE market_data.new (a Int8) ORDER BY a'
refused "a dropped table" ACCESS_DENIED "$open" "$password" 'DROP TABLE market_data.daily_prices'
refused "a read elsewhere" ACCESS_DENIED "$open" "$password" 'SELECT * FROM poros.other'
refused "leaving read-only" READONLY "$open" "$password" 'SET readonly = 0'
refused "a login without a password" AUTHENTICATION_FAILED "$locked" '' 'SELECT 1'
refused "a login with one that was never set" AUTHENTICATION_FAILED "$locked" "$password" 'SELECT 1'
[ "$(ask "$open" poros poros 'SELECT count() FROM market_data.daily_prices')" = 1 ] ||
  { echo "FAILED: the prices are not as they were"; exit 1; }
echo "ok: the engine's user reads the models and can do nothing else"
