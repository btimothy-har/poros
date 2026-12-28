#!/usr/bin/env bash
# Puts the files of a version's tag into a new folder: fetch-version.sh <tag> <folder>
# It refuses what is not an existing `v` tag, and a version from before the server's stack.
set -euo pipefail
tag=$1
folder=$2

refuse() {
  echo "::error::$*"
  exit 1
}
[[ $tag =~ ^v[0-9][0-9A-Za-z.-]*$ ]] || refuse "That is not a version tag. One looks like v0.3.0."
# Without --depth, which would cut the history of whatever repository this is run in, and without
# writing the tag there.
git fetch --quiet --no-tags origin "refs/tags/$tag" 2>/dev/null || refuse "There is no tag $tag."
mkdir "$folder"
git archive FETCH_HEAD | tar -x -C "$folder"
for file in core/Containerfile compose.yml airflow; do
  [ -e "$folder/$file" ] || refuse "$tag has no $file, so it cannot run on the server."
done
