#!/usr/bin/env bash
# Thin launcher for the Spoon source-level CFG command.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JAVA_HOME_DIR="$REPO_ROOT/java"
JAVA_CP="$JAVA_HOME_DIR/bytecode-cli/target/classes:\
$JAVA_HOME_DIR/bytecode-analysis/target/classes:\
$JAVA_HOME_DIR/bytecode-el/target/classes:\
$JAVA_HOME_DIR/bytecode-model/target/classes:\
$JAVA_HOME_DIR/bytecode-cli/target/dependency/*"

exec java \
  -Dorg.slf4j.simpleLogger.defaultLogLevel=warn \
  -cp "$JAVA_CP" tools.bytecode.cli.SrcCfgCommand "$@"
