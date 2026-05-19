#!/usr/bin/env bash
# parse-spring-configs — parse one or more Spring config paths and emit merged UnifiedBeans.
#
# Usage:
#   parse-web-xml --web-xml web.xml --spring | parse-spring-configs.sh
#   echo "/path/to/applicationContext.xml" | parse-spring-configs.sh
#
# Reads config file paths from stdin (one per line), calls parse-spring-beans on each,
# then merges all outputs with merge-beans.

set -euo pipefail

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

i=0
while IFS= read -r cfg; do
    [[ -z "$cfg" ]] && continue
    parse-spring-beans --spring-config "$cfg" > "$tmpdir/spring-$((i++)).json"
done

if [[ $i -eq 0 ]]; then
    echo '{"beans": {}}'
    exit 0
fi

# shellcheck disable=SC2046
merge-beans $(printf -- '--spring %s ' "$tmpdir"/spring-*.json)
