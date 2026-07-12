#!/usr/bin/env bash
# Test: BYTECODE_JAVA_OPTS overrides the default JVM heap flags, and running
# with it unset still works (preserving default behavior).
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

echo "bytecode_java_opts"

BYTECODE_SH="$REPO_ROOT/scripts/bytecode.sh"

if "$BYTECODE_SH" --help >/dev/null 2>&1; then
    pass "runs successfully with BYTECODE_JAVA_OPTS unset (default preserved)"
else
    fail "runs successfully with BYTECODE_JAVA_OPTS unset (default preserved)" "non-zero exit"
fi

override_heap=$(BYTECODE_JAVA_OPTS="-Xmx321m -XshowSettings:vm" "$BYTECODE_SH" --help 2>&1 >/dev/null \
    | grep "Max. Heap Size")

assert_file_contains <(echo "$override_heap") "321.00M" \
    "BYTECODE_JAVA_OPTS overrides heap size"

report
