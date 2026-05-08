#!/usr/bin/env bash
# Test: Prolog dump_facts.pl roundtrip — load facts, run noop pass, dump, compare.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROLOG_FIXTURES="$REPO_ROOT/prolog/test-fixtures"
PROLOG_LIB="$REPO_ROOT/prolog/lib"
PROLOG_PASSES="$REPO_ROOT/prolog/passes"

# Skip if Prolog infrastructure is not yet implemented (TDD: test written first)
if [ ! -f "$PROLOG_LIB/driver.pl" ] || [ ! -f "$PROLOG_PASSES/pass00_noop.pl" ]; then
    echo "SKIP: Prolog infrastructure not yet implemented (driver.pl, pass00_noop.pl)"
    exit 0
fi

OUT="$(mktemp -d)"
trap "rm -rf $OUT" EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); echo "  ✓ $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  ✗ $1"; echo "    $2"; }

echo "prolog roundtrip (noop pass)"

# Run driver: input → noop pass → output
swipl -g "main" "$PROLOG_LIB/driver.pl" -- \
  "$PROLOG_FIXTURES/roundtrip_input.pl" \
  "$PROLOG_PASSES/pass00_noop.pl" \
  "$OUT/roundtrip_output.pl"

if [ $? -eq 0 ]; then
    pass "driver exits 0"
else
    fail "driver exits 0" "exit code was $?"
fi

# Output file exists and is non-empty
if [ -s "$OUT/roundtrip_output.pl" ]; then
    pass "output file is non-empty"
else
    fail "output file is non-empty" "file is empty or missing"
fi

# Compare facts (strip comments, sort, compare)
grep -v '^%' "$PROLOG_FIXTURES/roundtrip_input.pl" \
  | grep -v '^:-' | grep -v '^$' | sort > "$OUT/input_facts.txt"
grep -v '^%' "$OUT/roundtrip_output.pl" \
  | grep -v '^:-' | grep -v '^$' | sort > "$OUT/output_facts.txt"

if diff -q "$OUT/input_facts.txt" "$OUT/output_facts.txt" > /dev/null 2>&1; then
    pass "output facts match input facts"
else
    fail "output facts match input facts" \
         "$(diff "$OUT/input_facts.txt" "$OUT/output_facts.txt" | head -20)"
fi

# Spot-check: specific predicates survived roundtrip
for pred in "method_id(m1" "class_id(c1" "cfg_block(m1" "data_flows(m1" "ast_node(a1"; do
    if grep -q "$pred" "$OUT/roundtrip_output.pl"; then
        pass "output contains $pred"
    else
        fail "output contains $pred" "predicate missing from output"
    fi
done

# Referential order: identity facts appear before cfg facts
IDENTITY_LINE=$(grep -n "method_id(m1" "$OUT/roundtrip_output.pl" | head -1 | cut -d: -f1)
CFG_LINE=$(grep -n "cfg_block(m1" "$OUT/roundtrip_output.pl" | head -1 | cut -d: -f1)
if [ "$IDENTITY_LINE" -lt "$CFG_LINE" ]; then
    pass "identity facts emitted before cfg facts"
else
    fail "identity facts emitted before cfg facts" \
         "method_id at line $IDENTITY_LINE, cfg_block at line $CFG_LINE"
fi

echo ""
TOTAL=$((PASS + FAIL))
echo "Results: $PASS/$TOTAL passed"
[ "$FAIL" -eq 0 ] || exit 1
