#!/usr/bin/env bash
# Starts or stops the whole stack of the compose.yml that lies one folder up: stack.sh start|stop
#
# poros.service runs it on the server. On a Mac, which has no systemd, a trial of the deploy runs it itself.
# From the environment it takes POROS_ROOT, POROS_ENV_FILE, which is the path of the file with the secrets,
# POROS_IMAGE and POROS_DBT_IMAGE.
#
# It prints only its own words, and never a value or a path, because a deploy shows them in a public log.
# What podman says goes to deploy.log in the root folder.
set -euo pipefail
umask 077

: "${POROS_ROOT:?}" "${POROS_ENV_FILE:?}"
release=$(cd "$(dirname "$0")/.." && pwd)
log=$POROS_ROOT/deploy.log
project=poros-server
stores=(postgres clickhouse)

say() { echo "stack: $*" | tee -a "$log"; }
fail() {
  say "FAILED: $*"
  exit 1
}
# Nothing was touched yet, and the unit tries again. Not in deploy.log, which would fill up with it.
not_yet() {
  echo "stack: waiting, and trying again soon: $*"
  exit 75
}

# Every container of Poros, also those that are not compose's: what Airflow's tasks and the waker start
# through podman's socket is named poros-<something> too. But not a deploy's checks, which it removes itself:
# while the unit tries a broken version again and again, the next deploy has to get through them.
# ours [--all], which also gives those that have ended
ours() {
  local names
  names=$(podman ps "$@" --filter 'name=^poros-' --format '{{.Names}}') || return
  grep -v "^${project}_check_" <<<"$names" || true
}

# It needs no secret, so it works when their file is gone. Its limits make 85 seconds, and poros.service
# allows 90.
stop() {
  local databases others left
  databases=$(printf "${project}_%s_1\n" "${stores[@]}")
  others=$(ours | grep -vxF "$databases" || true)
  databases=$(ours | grep -xF "$databases" || true)
  [ -z "$others$databases" ] || say "stopping what runs"
  # The databases last, so that whoever writes to them can end first
  # shellcheck disable=SC2086
  [ -z "$others" ] || timeout 25 podman stop --ignore --time 20 $others >>"$log" 2>&1 ||
    say "not everything ended by itself"
  # shellcheck disable=SC2086
  [ -z "$databases" ] || timeout 40 podman stop --time 35 $databases >>"$log" 2>&1 ||
    say "a database did not end by itself"
  # podman can leave a container that others depend on, and still say that all went well. And a task can
  # have asked for its container just before the scheduler went.
  for _ in 1 2 3; do
    left=$(ours --all)
    [ -n "$left" ] || break
    # shellcheck disable=SC2086
    timeout 6 podman rm --force --time 0 --depend --ignore --volumes $left >>"$log" 2>&1 || true
  done
  # On a line of its own, so that a podman that does not answer is not taken for a yes
  left=$(ours --all)
  [ -z "$left" ] || fail "not every container could be removed"
  # podman refuses while a deploy's check uses it
  for network in poros-server poros-sandbox; do
    ! podman network exists "$network" || podman network rm "$network" >>"$log" 2>&1 || true
  done
}

# What can take long runs beside this script, so that a signal to end is heard at once and passed on.
# `timeout` hands it to all that it started.
running=
long() {
  "$@" >>"$log" 2>&1 &
  running=$!
  wait "$running"
}
trap '[ -z "$running" ] || kill "$running" 2>/dev/null; exit 143' TERM

# Those of these services that are not healthy, or do not run where they have no health check
not_healthy() {
  local service state
  for service in "$@"; do
    state=$(podman inspect --format '{{with .State.Health}}{{.Status}}{{end}}/{{.State.Status}}' \
      "${project}_${service}_1" 2>/dev/null) || state="not there"
    [[ $state = healthy/* || $state = /running ]] || echo "$service ($state)"
  done
}
# podman-compose waits without end for a container that never gets healthy, so it gets a limit.
bring_up() {
  local limit=$1 ended=0 bad deadline
  shift
  deadline=$((SECONDS + limit))
  long timeout "$limit" "${compose[@]}" up --detach --no-build "$@" || ended=$?
  while bad=$(not_healthy "$@") && [ -n "$bad" ]; do
    [ "$ended" = 0 ] && [ "$SECONDS" -lt "$deadline" ] || fail "not healthy: $(tr '\n' ' ' <<<"$bad")"
    sleep 3
  done
}

start() {
  local checked missing services
  [ -s "$POROS_ENV_FILE" ] && [ -r "$POROS_ENV_FILE" ] || not_yet "the file with the secrets is not there"
  if [ -z "${POROS_PODMAN_SOCKET:-}" ]; then
    POROS_PODMAN_SOCKET=$(podman info --format '{{.Host.RemoteSocket.Path}}' 2>>"$log")
    export POROS_PODMAN_SOCKET=${POROS_PODMAN_SOCKET#unix://}
  fi
  # The seats' files are those of the version. Exported empty, it wins over the file, and compose.yml takes
  # the version's own folder.
  export POROS_SEATS_DIR=
  compose=(podman-compose --env-file "$POROS_ENV_FILE" -f "$release/compose.yml")
  # For a trial without EODHD
  if [ "${POROS_STAND_IN:-}" = yes ]; then compose+=(-f "$release/core/tests/stand_in/compose.yml"); fi
  if ! checked=$("${compose[@]}" config --quiet 2>&1); then
    # The names of what is missing, and nothing else of what it said
    missing=$(grep -oE 'required variable [A-Z_]+' <<<"$checked" | sort -u | tr '\n' ' ' || true)
    not_yet "the compose file cannot be used. ${missing:-Its own message is not shown here}"
  fi
  services=$("${compose[@]}" config --services 2>>"$log")

  # Containers that a crash or a power cut left behind remember old settings, so all are made anew.
  stop
  say "starting the databases"
  bring_up 300 "${stores[@]}"
  say "running poros migrate"
  long timeout 300 "${compose[@]}" --profile commands run --rm --no-deps -T poros migrate ||
    fail "poros migrate failed"
  say "starting the rest"
  # shellcheck disable=SC2086
  bring_up 600 $services
  say "every container is healthy"
}

case ${1:-} in
  start | stop) "$1" ;;
  *)
    echo "usage: stack.sh start|stop"
    exit 2
    ;;
esac
