#!/usr/bin/env bash
# Runs prove.sh in a Linux machine that is made for it and removed afterwards:
#   PODMAN="sudo podman" systemd/tests/machine.sh <folder with the files of v0.8.0>
#
# PODMAN is a podman with root's rights. On a Mac that is the one of podman's machine,
# "podman --connection podman-machine-default-root", which has nothing of the shared stores.
set -euo pipefail
old=$(cd "$1" && pwd)
cd "$(dirname "$0")/../.."
read -ra podman <<<"${PODMAN:?}"
name=poros-unit-machine
clean() {
  "${podman[@]}" rm --force --ignore --time 5 --volumes $name >/dev/null 2>&1 || true
  "${podman[@]}" volume rm --force $name >/dev/null 2>&1 || true
  [ -n "${KEEP_IMAGES:-}" ] || "${podman[@]}" rmi --ignore localhost/$name >/dev/null 2>&1 || true
}
trap clean EXIT

"${podman[@]}" build --quiet --tag localhost/$name systemd/tests
# It has a limit of processes, so that the podman inside can set its own, and a volume, because podman's
# layers cannot lie on another podman's.
"${podman[@]}" run --detach --name $name --privileged --systemd=always --pids-limit=20000 \
  --volume $name:/home --volume "$PWD:/repository:ro" --volume "$old:/old:ro" localhost/$name >/dev/null
"${podman[@]}" exec $name sh -c 'for _ in $(seq 30); do systemctl is-active --quiet systemd-logind && exit; sleep 1; done
  echo "FAILED: the machine has no login service"; journalctl --no-pager -n 40; exit 1'
"${podman[@]}" exec $name bash /repository/systemd/tests/prove.sh /old
