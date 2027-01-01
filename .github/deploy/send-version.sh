#!/usr/bin/env bash
# Sends a version's stack to the server and has it run there, in one login:
#   send-version.sh <version> <image> <dbt's image, or nothing> <folder with the version's files>
# All of the version's files go, so that no list here has to follow where they are, and beside them
# today's switch-version.sh, and today's unit for a version that has none. Where they go, and which env
# file the server has, comes from the environment.
set -euo pipefail
version=$1
image=$2
dbt_image=$3
files=$4
: "${DEPLOY_SSH_KEY:?}" "${DEPLOY_HOST:?}" "${DEPLOY_SSH_USER:?}" "${ENVIRONMENT_CONFIG_FILE:?}"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
(umask 077 && printf '%s\n' "$DEPLOY_SSH_KEY" >"$work/key")
mkdir "$work/send"
cp -R "$files" "$work/send/version"
cp "$(dirname "$0")/switch-version.sh" "$work/send/"
cp -R "$(dirname "$0")/../../systemd" "$work/send/"
tar -c -C "$work/send" -f "$work/send.tar" .

# The tailnet already proves which machine answers, so a host key that is new is taken.
options=(-i "$work/key" -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=30
  -o ServerAliveInterval=15 -o StrictHostKeyChecking=accept-new
  -o "UserKnownHostsFile=$work/known_hosts")
# shellcheck disable=SC2016
remote='set -e; in=$(mktemp -d); trap "rm -rf $in" EXIT; tar -x -C "$in"; bash "$in/switch-version.sh"'
status=0
# Errors can hold the address or a value, so ssh's and the server's are dropped. What the script on
# the server has to say comes on stdout.
# shellcheck disable=SC2029
ssh "${options[@]}" "$DEPLOY_SSH_USER@$DEPLOY_HOST" \
  "$remote $(printf '%q %q %q' "$version" "$image" "$dbt_image") \"\$in/version\" $(printf '%q' "$ENVIRONMENT_CONFIG_FILE")" \
  <"$work/send.tar" 2>/dev/null || status=$?
if [ "$status" = 255 ]; then
  echo "::error::The server could not be reached, or refused the login. The reason is not shown, because this log is public."
elif [ "$status" != 0 ]; then
  echo "::error::The deploy failed on the server. The line above says why, or deploy.log on the server."
fi
exit "$status"
