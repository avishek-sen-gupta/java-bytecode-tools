#!/usr/bin/env bash
# Thin launcher for the source-level interprocedural CFG tool.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODULE="$REPO_ROOT/java/source-cfg"
JAVA_CP="$MODULE/target/classes:$MODULE/target/dependency/*"

# javac holds every attributed tree in memory, and both javac and the CFG builder recurse once per
# arm of an else-if chain (generated code has thousands). Override for very large codebases, e.g.:
#   SRC_XCFG_JAVA_OPTS="-Xmx16g" scripts/src-xcfg.sh ...
JAVA_OPTS="${SRC_XCFG_JAVA_OPTS:--Xmx8g -Xss64m}"

# shellcheck disable=SC2086 # $JAVA_OPTS is intentionally word-split
exec java $JAVA_OPTS -cp "$JAVA_CP" org.mojo.tools.sourcecfg.cli.SrcXcfgCommand "$@"
