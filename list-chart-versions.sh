#!/usr/bin/env bash
# Lists the charts the umbrella chart ilm takes from the registry: the repository that releases each one, the
# pinned version and the latest released version. Needs curl, jq and yq, and no registry login.
# On a branch whose name starts with "release" it fails while a pin is a development version.
set -euo pipefail
export LC_ALL=C

cd "$(dirname "$0")"

registry=hub.omnitrustregistry.com
project=ilm-helm
pins=$(yq '.dependencies[] | [.name, .version, (.repository | key | headComment)] | @tsv' charts/ilm/Chart.yaml)
branch=$(git branch --show-current)
tags=$(mktemp -d)
trap 'rm -rf "$tags"' EXIT

# Some tag lists take the registry seconds, so they are fetched together.
names=()
scopes=""
while IFS=$'\t' read -r name _; do
  names+=("$name")
  scopes+="&scope=repository:$project/$name:pull"
done <<< "$pins"
token=$(curl -fsS --max-time 30 "https://$registry/service/token?service=harbor-registry$scopes" | jq -r .token)
requests=()
for name in "${names[@]}"; do
  requests+=(-o "$tags/$name" "https://$registry/v2/$project/$name/tags/list")
done
curl -fsS --fail-early --parallel --max-time 60 -H "Authorization: Bearer $token" "${requests[@]}"

# X.Y.Z-N is a chart-only release made after X.Y.Z, so the last version of this order is the latest release.
latest_release() {
  local name=$1
  jq -r '.tags[]? | select(test("^[0-9]+[.][0-9]+[.][0-9]+(-p?[0-9]+)*$") and . != "0.0.0")' "$tags/$name" | sort -V | tail -n 1
}

row='%-32s %-46s %-22s %-16s %s\n'
development=""
# shellcheck disable=SC2059 # the format is a constant
printf "$row" CHART "RELEASED FROM" PINNED "LATEST RELEASE" NOTE
while IFS=$'\t' read -r name version comment; do
  if [[ ! $comment =~ ^released\ from\ ([^,]+), ]]; then
    echo "charts/ilm/Chart.yaml does not name the repository that releases $name" >&2
    exit 1
  fi
  source=${BASH_REMATCH[1]}
  latest=$(latest_release "$name")

  note=""
  if [[ $version == *-develop || $version == 0.0.0 ]]; then
    note="development version"
    development+=" $name"
  elif [[ $version != "$latest" ]]; then
    note="not the latest release"
  fi
  # shellcheck disable=SC2059
  printf "$row" "$name" "$source" "$version" "${latest:-none}" "$note"
done <<< "$pins"

if [[ $branch == release* && -n $development ]]; then
  echo "A release cannot pin development versions:$development" >&2
  exit 1
fi
