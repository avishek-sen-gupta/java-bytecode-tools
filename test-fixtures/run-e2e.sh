#!/usr/bin/env bash
# End-to-end test runner for java-bytecode-tools.
# Runs each test case in test-fixtures/tests/ in parallel (default: 4 jobs).
# Set JOBS=N to override the parallelism level.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TESTS_DIR="$SCRIPT_DIR/tests"
JOBS="${JOBS:-4}"

# ── Shared setup (runs once) ──────────────────────────────────────
# Compiles fixtures, builds tools, and generates shared artifacts
# (callgraph.json, dump-*.json) into test-fixtures/target.
source "$SCRIPT_DIR/lib-test.sh"
setup
export SHARED_OUT="$OUT"

# ── Per-test runner (invoked by parallel) ────────────────────────
RESULTS_DIR="$(mktemp -d)"
export RESULTS_DIR
trap 'rm -rf "$RESULTS_DIR"' EXIT

_run_test() {
    local test_file="$1"
    local name
    name="$(basename "$test_file" .sh)"
    echo "── $name ──"
    if bash "$test_file"; then
        touch "$RESULTS_DIR/PASS:$name"
    else
        touch "$RESULTS_DIR/FAIL:$name"
    fi
}
export -f _run_test

# ── Parallel execution ────────────────────────────────────────────
# --group buffers each job's output so test results don't interleave.
if command -v parallel >/dev/null 2>&1; then
    parallel --group -j"$JOBS" _run_test ::: "$TESTS_DIR"/test_*.sh
else
    # Fallback: sequential
    for test_file in "$TESTS_DIR"/test_*.sh; do
        _run_test "$test_file"
    done
fi

# ── Tally results ─────────────────────────────────────────────────
PASSED=0
FAILED=0
FAILURES=()

for f in "$RESULTS_DIR"/*; do
    [[ -e "$f" ]] || continue
    base="$(basename "$f")"
    if [[ "$base" == PASS:* ]]; then
        PASSED=$((PASSED + 1))
    else
        FAILED=$((FAILED + 1))
        FAILURES+=("${base#FAIL:}")
    fi
done

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
TOTAL=$((PASSED + FAILED))
echo "Test cases: $PASSED/$TOTAL passed"
if [ "$FAILED" -gt 0 ]; then
    echo "$FAILED FAILED:"
    for f in "${FAILURES[@]}"; do
        echo "  - $f"
    done
    exit 1
else
    echo "All test cases passed."
fi
