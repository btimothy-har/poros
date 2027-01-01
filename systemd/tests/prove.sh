#!/usr/bin/env bash
# Shows that poros.service starts and stops the whole stack, in an account that is made as drydock makes one:
#   systemd/tests/prove.sh <folder with the files of v0.8.0>
#
# machine.sh beside it makes the Linux machine for it, which is thrown away afterwards: this leaves an
# account, /data, /nix and /run/drydock behind. The stand-in takes EODHD's place, so no real call is made.
# Version 0.8.0 is the last one that had no unit.
set -euo pipefail
old=$(realpath "$1")
repository=$(cd "$(dirname "$0")/../.." && pwd)
app=app-poros-trial
home=/home/$app
root=/data/poros-trial
secrets=/run/drydock/secrets/$app/secrets.env
unit=poros.service

[ "$(id -u)" = 0 ] || { echo "run it as root, on a machine that is thrown away"; exit 2; }
! id "$app" >/dev/null 2>&1 || { echo "there is an account $app already"; exit 2; }

step() { echo "== ${SECONDS}s $*"; }
wrong() {
  echo "FAILED: $*"
  exit 1
}
as_app() { (cd "$home" && runuser -u "$app" -- env HOME="$home" XDG_RUNTIME_DIR="/run/user/$uid" "$@"); }
containers() { as_app podman ps --all --format '{{.Names}}'; }
ids() { as_app podman ps --quiet --no-trunc --filter name=^poros-server_ | sort; }
property() { as_app systemctl --user show --property "$1" --value "$unit"; }
at_the_end() {
  code=$?
  [ $code = 0 ] || {
    journalctl --no-pager "_UID=$uid" -n 60 | cut -c1-200
    tail -n 60 "$root/deploy.log" | cut -c1-300
    as_app podman ps --all
  } || true
  exit $code
}

# What drydock makes: the account with linger, its time to end, its folder, its secrets, podman's units
useradd --create-home --shell /bin/bash "$app"
uid=$(id -u "$app")
trap at_the_end EXIT
install -d "/etc/systemd/system/user@$uid.service.d"
printf '[Service]\nTimeoutStopSec=5min\n' >"/etc/systemd/system/user@$uid.service.d/zz-drydock.conf"
systemctl daemon-reload
loginctl enable-linger "$app"
install -d -o "$app" -g "$app" "$root" "$(dirname "$secrets")"
install -d /nix/var/nix/profiles/drydock-app/share/systemd/user
mv /usr/lib/systemd/user/podman* /nix/var/nix/profiles/drydock-app/share/systemd/user/
secret() { openssl rand -hex 24; }
cat >"$secrets" <<ENV
POROS_ROOT=$root
AIRFLOW_PORT=18080
POROS_DATABASE_PASSWORD=$(secret)
POROS_CLICKHOUSE_PASSWORD=$(secret)
AIRFLOW_DATABASE_PASSWORD=$(secret)
AIRFLOW_ADMIN_PASSWORD=$(secret)
AIRFLOW_SECRET_KEY=$(secret)
EODHD_API_KEY=not-a-real-key
EODHD_BASE_URL=http://eodhd:8000/api
ENV
chown "$app" "$secrets"
chmod 600 "$secrets"

new=$home/new
mkdir "$new"
tar -c -C "$repository" --exclude=./.git --exclude=./var --exclude=.venv --exclude=target . | tar -x -C "$new"
cp -R "$old" "$home/old"
chown -R "$app:$app" "$new" "$home/old"

step "making the images"
{
  as_app podman build --quiet --tag localhost/poros:trial "$new/core" &
  as_app podman build --quiet --tag localhost/poros-dbt:trial "$new/dbt" &
  for image in $(sed -n 's/^ *image: *\(docker.io.*\)/\1/p' "$new/compose.yml" | sort -u); do
    as_app podman pull --quiet "$image" &
  done
  for job in $(jobs -p); do wait "$job"; done
}

# deploy <whose script> <version> <whose files>
deploy() {
  as_app env POROS_STAND_IN=yes bash "$1/.github/deploy/switch-version.sh" "$2" \
    localhost/poros:trial localhost/poros-dbt:trial "$3" "$secrets"
}
# Every service that has no profile, and the stand-in
expected='airflow-api airflow-dag-processor airflow-scheduler clickhouse eodhd postgres'
runs() {
  local service names
  names=$(as_app podman ps --filter name=^poros-server_ --format '{{.Names}} {{.Status}}' | grep healthy |
    sed -E 's/^poros-server_(.*)_1 .*/\1/' | sort | tr '\n' ' ')
  [ "$names" = "$expected " ] || wrong "$1: healthy are $names"
  [ "$(property ActiveState)" = active ] || wrong "$1: the unit is $(property ActiveState)"
  for service in $(ids); do
    ! grep -q "$service" <<<"${before:-}" || wrong "$1: an old container is still there"
  done
  before=$(ids)
}
sql() { as_app podman exec poros-server_postgres_1 psql -U poros -qtAc "$1"; }
bronze() {
  # shellcheck disable=SC2016
  as_app podman exec poros-server_clickhouse_1 sh -c \
    'clickhouse-client --user poros --password "$CLICKHOUSE_PASSWORD" --query "$1"' sh "$1"
}
data_is_there() {
  [ "$(sql 'select n from trial')" = 7 ] || wrong "Postgres lost a row"
  [ "$(bronze 'select n from poros.trial')" = 7 ] || wrong "ClickHouse lost a row"
  [ "$(cat "$root/archive/trial")" = 7 ] || wrong "the archive lost a file"
  ! as_app podman logs poros-server_postgres_1 2>&1 | grep 'not properly shut down' ||
    wrong "Postgres was cut off"
}
# As a task of Airflow's does it: through podman's socket, and not compose's. It ignores the signal to end.
a_task() {
  as_app podman --url "unix:///run/user/$uid/podman/podman.sock" run --detach --name poros-build-trial \
    --network poros-server --userns keep-id:uid=1000,gid=1000 --entrypoint sleep localhost/poros:trial 1000 >/dev/null
}
allowed=$(sed -n 's/^TimeoutStopSec=//p' "$repository/systemd/$unit")
account_stops() {
  local began=$SECONDS since lines
  since=$(date +%s.%N)
  systemctl stop "user@$uid.service"
  echo "the account stopped in $((SECONDS - began)) s, and the unit may take $allowed"
  [ $((SECONDS - began)) -lt "$allowed" ] && [ "$allowed" -lt 300 ] || wrong "the stop took too long"
  ! pgrep -u "$uid" -l || wrong "something of the account still runs"
  # systemd itself may end no container before the unit has stopped.
  lines=$(journalctl "_UID=$uid" --since "@$since" --no-pager -o cat)
  grep -q 'Stopped poros.service' <<<"$lines" || wrong "the journal has no stop of the unit"
  ! sed '/Stopped poros.service/,$d' <<<"$lines" | grep 'Stopping libpod-' ||
    wrong "containers were ended beside the unit, and not by it"
}
# until_active <seconds>
until_active() {
  local deadline=$((SECONDS + $1))
  until [ "$(property ActiveState)" = active ]; do
    [ "$SECONDS" -lt "$deadline" ] || wrong "the unit is not up after $1 s"
    sleep 2
  done
}

step "version 0.8.0 is deployed the old way"
deploy "$home/old" v0.8.0 "$home/old"
as_app systemctl --user is-enabled podman-restart.service
before=$(ids)
mark=$(wc -c <"$root/deploy.log")

step "a deploy moves it over to the unit"
deploy "$new" v0.9.0 "$new"
runs "after the move"
[ "$(as_app systemctl --user is-enabled "$unit")" = enabled ] || wrong "the unit is not enabled"
! as_app systemctl --user is-enabled podman-restart.service || wrong "podman-restart.service is still enabled"
sql 'create table trial as select 7 as n'
bronze 'create table poros.trial engine = MergeTree order by n as select 7 as n'
echo 7 | as_app tee "$root/archive/trial" >/dev/null

step "a container whose process is killed comes back"
scheduler=poros-server_airflow-scheduler_1
killed=$(as_app podman inspect --format '{{.State.Pid}}' $scheduler)
kill -9 "$killed"
back=no
for _ in $(seq 60); do
  sleep 1
  now=$(as_app podman inspect --format '{{.State.Pid}}' $scheduler)
  # Its health is asked anew, because podman still has the answer from before.
  if [[ $now != 0 && $now != "$killed" ]] && as_app podman healthcheck run $scheduler >/dev/null 2>&1; then
    back=yes
    break
  fi
done
[ $back = yes ] || wrong "the scheduler did not come back"

step "the account stops, with a task running, and starts without the secrets"
a_task
account_stops
mv "$secrets" "$root/kept"
systemctl start "user@$uid.service"
sleep 25
[ -z "$(containers)" ] || wrong "there are containers before the secrets: $(containers)"
waited=$(journalctl "_UID=$uid" --no-pager -o cat | grep -c '^stack: waiting, and trying again soon: the file' || true)
[ "$waited" -ge 2 ] || wrong "the unit said only $waited times that it waits"
mv "$root/kept" "$secrets"
step "the secrets appear"
until_active 400
runs "after the secrets appeared"
data_is_there

step "the account stops and starts, with the secrets there, and stops again in the middle of that start"
account_stops
systemctl start "user@$uid.service"
began=$SECONDS
until containers | grep -q airflow-api; do
  [ $((SECONDS - began)) -lt 120 ] || wrong "the start did not come as far as Airflow"
  sleep 1
done
account_stops
step "the account starts, with the secrets there"
systemctl start "user@$uid.service"
until_active 400
runs "after the account's start"
data_is_there

# 0.8.0 has no unit, so it gets the one of the deploy.
step "0.8.0 is deployed again, through the unit, with the profile of the API switched on"
a_task
printf 'COMPOSE_PROFILES=engine\nPOROS_API_TOKEN=%s\n' "$(secret)" >>"$secrets"
expected="airflow-api airflow-dag-processor airflow-scheduler api clickhouse eodhd postgres"
deploy "$new" v0.8.0 "$home/old"
runs "after the second deploy"
[ "$(cat "$root/release-version")" = v0.8.0 ] || wrong "the version is not the other one"
diff -r "$new/systemd" "$root/release/systemd" || wrong "0.8.0 did not get the unit of the deploy"
cmp "$home/old/compose.yml" "$root/release/compose.yml" || wrong "the files are not those of 0.8.0"
! containers | grep poros-build-trial || wrong "the task's container is still there"
data_is_there

step "no secret is in a log, the unit or its settings"
said=$(journalctl "_UID=$uid" --no-pager -o cat && tail -c "+$((mark + 1))" "$root/deploy.log" && cat "$home"/.config/poros/* "$home/.config/systemd/user/$unit")
while IFS='=' read -r name value; do
  case $name in
    *PASSWORD | *KEY | *TOKEN) ! grep -qF "$value" <<<"$said" || wrong "the value of $name was written down" ;;
  esac
done <"$secrets"
step "all of it holds"
