#!/usr/bin/env bash
# Thin launcher for the picocli-based bytecode CLI.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JAVA_HOME_DIR="$REPO_ROOT/java"
JAVA_CP="$JAVA_HOME_DIR/bytecode-cli/target/classes:\
$JAVA_HOME_DIR/bytecode-analysis/target/classes:\
$JAVA_HOME_DIR/bytecode-el/target/classes:\
$JAVA_HOME_DIR/bytecode-model/target/classes:\
$JAVA_HOME_DIR/bytecode-cli/target/dependency/*"

# Override for very large classpaths, e.g.:
#   BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" scripts/bytecode.sh ...
JAVA_OPTS="${BYTECODE_JAVA_OPTS:--Xss4m -Xmx8g}"

# shellcheck disable=SC2086 # $JAVA_OPTS is intentionally word-split
exec java $JAVA_OPTS \
  -Dorg.slf4j.simpleLogger.defaultLogLevel=info \
  -Dorg.slf4j.simpleLogger.showDateTime=true \
  -Dorg.slf4j.simpleLogger.dateTimeFormat="HH:mm:ss.SSS" \
  -cp "$JAVA_CP" org.mojo.tools.bytecode.cli.CLI "$@"
