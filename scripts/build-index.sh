#!/usr/bin/env bash
# Build the DuckDB program model index from application classes.
#
# Usage:
#   build-index.sh --app <classpath> [--deps <classpath>] --db <output.duckdb> [--tsv-dir <dir>]
#
# --app      Colon-separated app JARs / class directories (required)
# --deps     Colon-separated dependency JARs for type resolution (optional)
# --db       Output DuckDB file path (required)
# --tsv-dir  Directory for intermediate TSV files (default: <db-dir>/tsv)

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BYTECODE="$REPO_ROOT/scripts/bytecode.sh"
PYTHON_DIR="$REPO_ROOT/python"

APP_CLASSPATH=""
DEP_CLASSPATH=""
DB_PATH=""
TSV_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --app)   APP_CLASSPATH="$2"; shift 2 ;;
    --deps)  DEP_CLASSPATH="$2"; shift 2 ;;
    --db)    DB_PATH="$2";       shift 2 ;;
    --tsv-dir) TSV_DIR="$2";    shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "$APP_CLASSPATH" || -z "$DB_PATH" ]]; then
  echo "Usage: $0 --app <classpath> [--deps <classpath>] --db <output.duckdb> [--tsv-dir <dir>]" >&2
  exit 1
fi

if [[ -z "$TSV_DIR" ]]; then
  TSV_DIR="$(dirname "$DB_PATH")/tsv"
fi

mkdir -p "$TSV_DIR"

# Step 1: Extract TSVs
echo "[build-index] Step 1: extracting TSVs to $TSV_DIR"
DEP_ARGS=""
if [[ -n "$DEP_CLASSPATH" ]]; then
  IFS=':' read -ra DEPS <<< "$DEP_CLASSPATH"
  for dep in "${DEPS[@]}"; do
    DEP_ARGS="$DEP_ARGS -ld $dep"
  done
fi

FIRST_APP="${APP_CLASSPATH%%:*}"
IFS=':' read -ra APPS <<< "$APP_CLASSPATH"
APP_ARGS=""
for app in "${APPS[@]}"; do
  APP_ARGS="$APP_ARGS -i $app"
done

"$BYTECODE" "$FIRST_APP" build-index $APP_ARGS $DEP_ARGS -d "$TSV_DIR" --scope app

# Step 2: Load into DuckDB
echo "[build-index] Step 2: loading TSVs into $DB_PATH"
uv --directory "$PYTHON_DIR" run build-index-db --tsv-dir "$TSV_DIR" --db "$DB_PATH"

# Step 3: Sanity check
echo "[build-index] Step 3: sanity check"
uv --directory "$PYTHON_DIR" run index-sanity-check --db "$DB_PATH"

echo "[build-index] Done. DB at $DB_PATH"
