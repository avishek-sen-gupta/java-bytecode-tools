#!/usr/bin/env bash
# Test: prolog-runner CLI end-to-end with noop pass on a real factbase.
# Validates full roundtrip: generate real factbase via pipeline → run noop pass → verify output.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

ENTRY_CLASS="com.example.app.OrderService"
ENTRY_METHOD="processOrder"

echo "prolog-runner E2E"

# ── Phase 1: Generate a real factbase via the existing pipeline ───────

echo ""
echo "Phase 1: Generate real factbase"

run_xtrace "$OUT/pr-xtrace.json" "$OUT/pr-xtrace.stmt-ast.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS" --from-method "$ENTRY_METHOD" \
  

assert_file_contains "$OUT/pr-xtrace.json" "trace" \
    "xtrace: generated trace"

$UV ftrace-inter-slice --input "$OUT/pr-xtrace.json" \
  --from "$ENTRY_CLASS" \
  --output "$OUT/pr-sliced.json"

assert_file_contains "$OUT/pr-sliced.json" "trace" \
    "ftrace-inter-slice: generated slice"

$UV ftrace-expand-refs --input "$OUT/pr-sliced.json" \
  --output "$OUT/pr-expanded.json"

assert_file_contains "$OUT/pr-expanded.json" "blocks" \
    "ftrace-expand-refs: expanded refs"

$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/pr-fw-calltree.json"

assert_file_contains "$OUT/pr-fw-calltree.json" "nodes" \
    "fw-calltree: generated calltree"

cat "$OUT/pr-fw-calltree.json" \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/pr-ddg-artifact.json"

assert_file_contains "$OUT/pr-ddg-artifact.json" "ddg" \
    "ddg-inter-cfg: generated ddg"

$UV ast-emit \
  --calltree "$OUT/pr-fw-calltree.json" \
  --source-dir "$FIXTURE/src" \
  --output "$OUT/pr-ast.json" 2>/dev/null

assert_file_contains "$OUT/pr-ast.json" "classes" \
    "ast-emit: generated ast"

$UV prolog-emit \
  --cfg "$OUT/pr-expanded.json" \
  --ddg "$OUT/pr-ddg-artifact.json" \
  --ast "$OUT/pr-ast.json" \
  --output "$OUT/pr-facts.pl" 2>/dev/null

assert_file_contains "$OUT/pr-facts.pl" "method_id(" \
    "prolog-emit: generated factbase"

# ── Phase 2: Run prolog-runner with noop pass ──────────────────────────

echo ""
echo "Phase 2: Run prolog-runner with noop pass"

swipl -g "main" "$REPO_ROOT/prolog/lib/driver.pl" -- \
  "$OUT/pr-facts.pl" \
  "$REPO_ROOT/prolog/passes/pass00_noop.pl" \
  "$OUT/pr-transformed.pl"

if [ $? -eq 0 ]; then
    pass "driver runs on real factbase"
else
    fail "driver runs on real factbase" "exit code was $?"
fi

test -s "$OUT/pr-transformed.pl" && pass "transformed factbase is non-empty" \
  || fail "transformed factbase is non-empty" "file is empty or missing"

# ── Phase 3: Verify key facts survived ─────────────────────────────────

echo ""
echo "Phase 3: Verify facts preserved"

assert_file_contains "$OUT/pr-transformed.pl" "method_id(" \
    "transformed: has method_id facts"
assert_file_contains "$OUT/pr-transformed.pl" "class_id(" \
    "transformed: has class_id facts"
assert_file_contains "$OUT/pr-transformed.pl" "cfg_block(" \
    "transformed: has cfg_block facts"
assert_file_contains "$OUT/pr-transformed.pl" "data_flows(" \
    "transformed: has data_flows facts"

# ── Phase 4: Verify key predicates are preserved ──────────────────────

echo ""
echo "Phase 4: Verify predicate preservation"

# Check that major fact groups survived (count should be identical for each)
for pred in "method_id" "method_class" "method_name" "class_id" "cfg_block" "cfg_edge" "data_flows" "calls" "ast_node"; do
    INPUT_COUNT=$(grep "^${pred}(" "$OUT/pr-facts.pl" | wc -l)
    OUTPUT_COUNT=$(grep "^${pred}(" "$OUT/pr-transformed.pl" | wc -l)
    if [ "$INPUT_COUNT" -eq "$OUTPUT_COUNT" ]; then
        pass "$pred: $INPUT_COUNT facts preserved"
    else
        fail "$pred: preserved" "input=$INPUT_COUNT output=$OUTPUT_COUNT"
    fi
done

report
