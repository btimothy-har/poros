#!/usr/bin/env bash
# Puts one version of the stack in place of the one that runs. .github/workflows/deploy.yml sends
# it to the server and runs it there, and it comes from main also when the version is an older one.
#
#   switch-version.sh <version> <image> <dbt's image> <folder with the version's files> <env file>
#
# The env file is the server's. dbt's image is empty for a version from before dbt was on the server.
#
# Its output ends up in a public log, so it prints only its own words, and never a value from the
# env file, nor its path.
# What podman says, and every error of the shell, goes to deploy.log in the root folder.
set -euo pipefail
umask 077

version=$1
image=$2
dbt_image=$3
files=$4
env_file=$5
wait_seconds=${POROS_DEPLOY_WAIT:-300}
# Podman may copy a whole image the first time that it starts for a container's user. For Airflow's
# that took 116 seconds on the server, and a slower disk or a larger image takes longer.
check_seconds=${POROS_DEPLOY_CHECK_LIMIT:-600}
units=/nix/var/nix/profiles/drydock-app/share/systemd/user
project=poros-server

say() { echo "deploy: $*"; }
told=no
fail() {
  say "FAILED: $*"
  told=yes
  exit 1
}
exec 2>/dev/null
trap '[ $? = 0 ] || [ $told = yes ] || say "FAILED: something unexpected. deploy.log may say more"' EXIT

# 1. All that can be checked while the old version still runs.
[ -s "$env_file" ] && [ -r "$env_file" ] ||
  fail "the env file is missing, empty or not readable. drydock writes it, and its path is the secret ENVIRONMENT_CONFIG_FILE on GitHub"
# The two values that this script needs itself. podman-compose reads the rest. The file is read as
# text and never run, so nothing in it is taken for a command.
root=
port=
while IFS= read -r line || [ -n "$line" ]; do
  [[ $line =~ ^[[:space:]]*(export[[:space:]]+)?(POROS_ROOT|AIRFLOW_PORT)[[:space:]]*=[[:space:]]*(.*)$ ]] || continue
  name=${BASH_REMATCH[2]}
  value=${BASH_REMATCH[3]}
  # As podman-compose takes it: quotes go, and so does a remark after the value.
  if [[ $value =~ ^\"([^\"]*)\"[[:space:]]*(#.*)?$ || $value =~ ^\'([^\']*)\'[[:space:]]*(#.*)?$ ]]; then
    value=${BASH_REMATCH[1]}
  elif [[ $value =~ ^[\"\'] ]]; then
    fail "$name in the env file has a quote that does not fit"
  else
    value=${value%%[[:space:]]#*}
    value=${value%"${value##*[![:space:]]}"}
  fi
  case $name in
    POROS_ROOT) root=$value ;;
    AIRFLOW_PORT) port=$value ;;
  esac
done <"$env_file"
# compose.yml has a default for the port, so it may be left out.
port=${port:-8080}
[[ $port =~ ^[1-9][0-9]{3,4}$ ]] && [ "$port" -ge 1024 ] && [ "$port" -le 65535 ] ||
  fail "AIRFLOW_PORT in the env file is not a port from 1024 to 65535"
[[ $root = /* ]] && [ -d "$root" ] || fail "POROS_ROOT in the env file is not the full path of a folder"
# What was checked is what podman-compose uses: an exported variable wins over the file.
export POROS_ROOT=$root AIRFLOW_PORT=$port
export POROS_IMAGE=$image POROS_DBT_IMAGE=$dbt_image
# The seats' files are those of the version. Exported empty, it wins over the env file, and compose.yml
# takes the version's own folder.
export POROS_SEATS_DIR=
log=$POROS_ROOT/deploy.log
exec 2>>"$log"
say "version $version. Details are in deploy.log in the root folder"
echo "== $(date -u +%FT%TZ) $version" >>"$log"

if [ -z "${POROS_PODMAN_SOCKET:-}" ]; then
  POROS_PODMAN_SOCKET=$(podman info --format '{{.Host.RemoteSocket.Path}}' 2>>"$log")
  export POROS_PODMAN_SOCKET=${POROS_PODMAN_SOCKET#unix://}
fi
# On a Mac the socket is inside podman's own machine, and always there. On Linux podman gives its
# path whether it is there or not.
if [ "$(podman info --format '{{.Host.ServiceIsRemote}}' 2>>"$log")" = false ] &&
  ! [ -S "$POROS_PODMAN_SOCKET" ]; then
  say "switching podman's socket on"
  # podman-restart brings the containers back after a reboot.
  {
    systemctl --user link "$units"/podman.{socket,service} "$units/podman-restart.service" &&
      systemctl --user enable --now podman.socket &&
      systemctl --user enable podman-restart.service
  } >>"$log" 2>&1 || fail "podman's socket could not be switched on"
  [ -S "$POROS_PODMAN_SOCKET" ] || fail "podman's socket was switched on, and is not where podman says"
fi

compose_in() {
  compose=(podman-compose --env-file "$env_file" -f "$1/compose.yml")
  # For a trial on a Mac
  if [ "${POROS_STAND_IN:-}" = yes ]; then compose+=(-f "$1/core/tests/stand_in/compose.yml"); fi
}
compose_in "$files"
if ! checked=$("${compose[@]}" config --quiet 2>&1); then
  # The names of what is missing, and nothing else of what it said.
  missing=$(grep -oE 'required variable [A-Z_]+' <<<"$checked" | sort -u | tr '\n' ' ' || true)
  fail "the compose file cannot be used. ${missing:-Its own message is not shown here}"
fi
# Every image, so that nothing has to be fetched once the old version is gone.
images=$("${compose[@]}" --profile commands config | sed -n 's/^ *image: *//p' | sort -u)
for one in $images; do
  podman image exists "$one" && continue
  say "pulling an image"
  podman pull "$one" >>"$log" 2>&1 || fail "the image could not be pulled. What runs was not touched"
done
# The new version itself says whether it can read the settings. Neither needs a database.
check() {
  local name=$1 refused=$2 started=$SECONDS container=${project}_check_$RANDOM
  shift 2
  timeout --kill-after 10 "$check_seconds" "${compose[@]}" --profile commands run --rm --no-deps -T \
    --name "$container" "$@" >>"$log" 2>&1 && return
  if [ $((SECONDS - started)) -ge "$check_seconds" ]; then
    # Its container can outlive it.
    timeout 60 podman rm --force --ignore --time 5 "$container" >>"$log" 2>&1 || true
    fail "$name was cut off at its limit of $check_seconds seconds, so it found nothing out. What runs was not touched"
  fi
  fail "$refused. What runs was not touched, and deploy.log says why"
}
say "checking the settings"
check "the check of the settings" "this version refuses its settings" poros check
# This one is also dbt's first start, whose copy would otherwise fall into the first build of a model. It
# reads the models and the address, and opens no connection.
if "${compose[@]}" --profile commands config --services | grep -qx dbt; then
  say "checking the models"
  check "the check of the models" "dbt cannot read this version's models" dbt parse
fi
say "checking the DAGs"
# shellcheck disable=SC2016
check "the check of the DAGs" "Airflow cannot read one of this version's DAGs" \
  -e CONNECTION_CHECK_MAX_COUNT=0 airflow-scheduler \
  bash -c 'for file in /opt/airflow/dags/*.py; do python "$file" || exit; done'

# 2. The old version makes way. A capture that runs is stopped, and so are an observe, an admission, a
# copy, a load, a build and a backfill: what they landed, observed, admitted, loaded or built stays, and
# a copy leaves whole tables. The next daily run goes on from there, a backfill waits for a new start,
# and a signal that no model's DAG has taken yet is kept in Airflow's database.
say "stopping what runs"
containers() { podman ps -aq --filter "label=io.podman.compose.project=$project"; }
old=$(containers)
# shellcheck disable=SC2086
[ -z "$old" ] || podman stop --time 60 $old >>"$log" 2>&1 || fail "the old version could not be stopped"
# podman can leave a container that others depend on, and still say that all went well. What stays
# would run on in the new version, so this goes on until none is left.
for _ in 1 2 3; do
  old=$(containers)
  # shellcheck disable=SC2086
  [ -z "$old" ] || podman rm --force --depend --ignore $old >>"$log" 2>&1 || true
done
[ -z "$(containers)" ] || fail "the old version's containers could not be removed"
# A build's container is named for its model, and only the running version knows which there are.
# shellcheck disable=SC2046
podman rm --force --ignore poros-capture poros-observe poros-admit poros-copy poros-load \
  poros-load-symbols poros-load-news poros-load-calendar poros-backfill $(podman ps -aq --filter 'name=^poros-build') >>"$log" 2>&1
rm -rf "$POROS_ROOT/release"
cp -R "$files" "$POROS_ROOT/release"
echo "$version" >"$POROS_ROOT/release-version"
compose_in "$POROS_ROOT/release"

# 3. The new version.
not_healthy() {
  local service state
  for service in "$@"; do
    state=$(podman inspect --format '{{.State.Health.Status}}' "${project}_${service}_1" 2>/dev/null) ||
      state="not there"
    [ "$state" = healthy ] || echo "$service ($state)"
  done
}
# podman-compose waits without end for a container that never gets healthy, so it gets a limit.
bring_up() {
  local ended=0 bad deadline
  deadline=$((SECONDS + wait_seconds))
  timeout "$wait_seconds" "${compose[@]}" up --detach --no-build "$@" >>"$log" 2>&1 || ended=$?
  while bad=$(not_healthy "$@") && [ -n "$bad" ]; do
    [ "$ended" = 0 ] && [ "$SECONDS" -lt "$deadline" ] ||
      fail "version $version did not come up. Not healthy: $(tr '\n' ' ' <<<"$bad")"
    sleep 3
  done
}
say "starting the databases"
bring_up postgres clickhouse
say "running poros migrate"
timeout "$wait_seconds" "${compose[@]}" --profile commands run --rm --no-deps -T poros migrate \
  >>"$log" 2>&1 || fail "poros migrate failed"
say "starting the rest"
# shellcheck disable=SC2046
bring_up $("${compose[@]}" config --services 2>>"$log")
say "version $version runs, and every container is healthy"
