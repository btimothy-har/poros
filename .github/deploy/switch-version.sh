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
#
# It starts and stops nothing of the stack by itself: poros.service does, which is in the version's folder
# systemd/, with the script that it runs.
set -euo pipefail
umask 077

version=$1
image=$2
dbt_image=$3
files=$4
env_file=$5
# Podman may copy a whole image the first time that it starts for a container's user. For Airflow's
# that took 116 seconds on the server, and a slower disk or a larger image takes longer.
check_seconds=${POROS_DEPLOY_CHECK_LIMIT:-600}
units=/nix/var/nix/profiles/drydock-app/share/systemd/user
project=poros-server
here=$(cd "$(dirname "$0")" && pwd)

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
# On a Mac podman runs in a machine of its own. There is no systemd to ask, and the socket is always there.
# On Linux podman gives the socket's path whether it is there or not.
managed=no
if [ "$(podman info --format '{{.Host.ServiceIsRemote}}' 2>>"$log")" = false ]; then managed=yes; fi
if [ $managed = yes ] && ! [ -S "$POROS_PODMAN_SOCKET" ]; then
  say "switching podman's socket on"
  {
    systemctl --user link "$units"/podman.{socket,service} &&
      systemctl --user enable --now podman.socket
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

# A version from before the unit gets today's, which came with this script or is in its repository.
for own in "$files/systemd" "$here/systemd" "$here/../../systemd"; do
  ! [ -e "$own/stack.sh" ] || break
done
[ -e "$own/stack.sh" ] || fail "the unit's files did not come with the deploy. What runs was not touched"

# 2. The old version makes way. A capture that runs is stopped, and so are an observe, an admission, a
# copy, a load, a build and a backfill: what they landed, observed, admitted, loaded or built stays, and
# a copy leaves whole tables. The next daily run goes on from there, a backfill waits for a new start,
# and a signal that no model's DAG has taken yet is kept in Airflow's database.
unit=poros.service
export POROS_ENV_FILE=$env_file
say "stopping what runs"
if [ $managed = yes ] && systemctl --user cat $unit >/dev/null 2>&1; then
  systemctl --user stop $unit >>"$log" 2>&1 || fail "the old version's unit could not be stopped"
fi
# Without the unit this takes down what runs, and with it there is nothing left to do.
bash "$own/stack.sh" stop >/dev/null 2>>"$log" || fail "the old version's containers could not be removed"
# Before the unit, podman's own started the containers after a reboot. Two would start them twice.
if [ $managed = yes ] && systemctl --user is-enabled --quiet podman-restart.service; then
  {
    systemctl --user stop podman-restart.service && systemctl --user disable podman-restart.service
  } >>"$log" 2>&1 || fail "podman-restart.service could not be switched off"
fi
rm -rf "$POROS_ROOT/release.new"
cp -R "$files" "$POROS_ROOT/release.new"
[ -e "$files/systemd/stack.sh" ] || cp -R "$own" "$POROS_ROOT/release.new/systemd"
rm -rf "$POROS_ROOT/release"
mv "$POROS_ROOT/release.new" "$POROS_ROOT/release"
echo "$version" >"$POROS_ROOT/release-version"

# 3. The new version.
began=$(wc -c <"$log")
say "starting version $version"
if [ $managed = yes ]; then
  config=${XDG_CONFIG_HOME:-$HOME/.config}
  mkdir -p "$config/poros" "$config/systemd/user/scope.d"
  # What the unit needs to know at each start, also when no deploy is there to say it. The secrets stay in
  # their file, and this has its path.
  for name in POROS_ROOT POROS_ENV_FILE POROS_IMAGE POROS_DBT_IMAGE POROS_STAND_IN; do
    echo "$name=${!name:-}"
  done >"$config/poros/stack.env"
  {
    cp "$POROS_ROOT/release/systemd/$unit" "$config/systemd/user/$unit" &&
      cp "$POROS_ROOT/release/systemd/scope.conf" "$config/systemd/user/scope.d/poros.conf" &&
      systemctl --user daemon-reload &&
      systemctl --user enable $unit
  } >>"$log" 2>&1 || fail "the unit could not be put in place. Nothing runs now"
  up() { systemctl --user start $unit; }
  after="The unit goes on trying. "
else
  up() { bash "$POROS_ROOT/release/systemd/stack.sh" start; }
  after=
fi
ended=0
up >/dev/null 2>>"$log" || ended=$?
# The script's own words, which are made for a public log
tail -c "+$((began + 1))" "$log" | grep '^stack: ' || true
[ $ended = 0 ] || fail "version $version did not come up. ${after}deploy.log says more"
say "version $version runs, and every container is healthy"
