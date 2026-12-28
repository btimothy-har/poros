#!/usr/bin/env bash
# Puts one version of the stack in place of the one that runs. .github/workflows/deploy.yml sends
# it to the server and runs it there, and it comes from main also when the version is an older one.
#
#   switch-version.sh <version> <image> <folder with the version's files>
#
# Its output ends up in a public log, so it prints only its own words, and never a value from a file.
# What podman says, and every error of the shell, goes to deploy.log in the root folder.
set -euo pipefail
umask 077

version=$1
image=$2
files=$3
settings=${POROS_SETTINGS:-/data/poros/settings.env}
secrets=${POROS_SECRETS:-/run/drydock/secrets/app-poros/secrets.env}
wait_seconds=${POROS_DEPLOY_WAIT:-300}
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
[ -s "$secrets" ] || fail "the secrets file is missing or empty. drydock writes it: $secrets"
[ -s "$settings" ] || fail "the settings file is missing or empty: $settings"
grep -q '^POROS_CAPTURE_MAX_REQUESTS=' "$settings" ||
  fail "the settings file does not name POROS_CAPTURE_MAX_REQUESTS, and a first start can capture at once"
# Read as text and never run, so a slip in the file is not taken for a command.
number=0
while IFS= read -r line || [ -n "$line" ]; do
  number=$((number + 1))
  [[ $line =~ ^[[:space:]]*(#|$) ]] && continue
  [[ $line =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]] || fail "line $number of the settings file is not NAME=value"
  name=${BASH_REMATCH[1]}
  value=${BASH_REMATCH[2]}
  # As a shell takes it: quotes go, and so does a remark after the value.
  if [[ $value =~ ^\"([^\"]*)\"[[:space:]]*(#.*)?$ || $value =~ ^\'([^\']*)\'[[:space:]]*(#.*)?$ ]]; then
    value=${BASH_REMATCH[1]}
  elif [[ $value =~ ^[\"\'] ]]; then
    fail "line $number of the settings file has a quote that does not fit"
  else
    value=${value%%[[:space:]]#*}
    value=${value%"${value##*[![:space:]]}"}
  fi
  export "$name=$value"
done <"$settings"
[[ $POROS_CAPTURE_MAX_REQUESTS =~ ^[0-9]*$ ]] || fail "POROS_CAPTURE_MAX_REQUESTS is not a whole number, or empty"
# What compose.yml has a default for may be left out.
port=${AIRFLOW_PORT:-8080}
[[ $port =~ ^[1-9][0-9]{3,4}$ ]] && [ "$port" -ge 1024 ] && [ "$port" -le 65535 ] ||
  fail "AIRFLOW_PORT is not a port from 1024 to 65535"
[[ ${POROS_CAPTURE_TIME:-08:00} =~ ^([01]?[0-9]|2[0-3]):[0-5]?[0-9]$ ]] || fail "POROS_CAPTURE_TIME is not a time such as 08:00"
[ -d "${POROS_ROOT:-}" ] || fail "POROS_ROOT in the settings file is not a folder"
export POROS_IMAGE=$image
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

# A variable that is exported wins over the file, so the settings win over the secrets.
compose_in() {
  compose=(podman-compose --env-file "$secrets" -f "$1/compose.yml")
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
images=$("${compose[@]}" config | sed -n 's/^ *image: *//p' | sort -u)
for one in "$image" $images; do
  podman image exists "$one" && continue
  say "pulling an image"
  podman pull "$one" >>"$log" 2>&1 || fail "the image could not be pulled. What runs was not touched"
done
# The new version itself says whether it can read the settings. Neither needs a database.
once() { timeout 120 "${compose[@]}" --profile commands run --rm --no-deps -T "$@" >>"$log" 2>&1; }
once poros check ||
  fail "this version refuses its settings, such as POROS_CAPTURE_START. What runs was not touched, and deploy.log says why"
once -e CONNECTION_CHECK_MAX_COUNT=0 airflow-scheduler python /opt/airflow/dags/daily.py ||
  fail "the daily run cannot be set up with POROS_CAPTURE_TIME and POROS_CAPTURE_TIME_ZONE. What runs was not touched, and deploy.log says why"

# 2. The old version makes way. A capture that runs is stopped: what it landed stays, and the next
# run goes on from there.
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
podman rm --force --ignore poros-capture >>"$log" 2>&1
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
