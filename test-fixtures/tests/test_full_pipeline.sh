#!/usr/bin/env bash
# Full pipeline E2E test: exercise ALL major tools in one coherent flow.
# Entry point: OrderService.processOrder
#
# Tools exercised (18):
#   buildcg, dump, xtrace, ftrace-expand-refs, ftrace-inter-slice,
#   ftrace-semantic, ftrace-validate, ftrace-semantic-to-dot,
#   rev-calltree, frames-print, calltree-to-dot (backward + forward),
#   fw-calltree, calltree-print, ddg-inter-cfg, ddg-slice,
#   ddg-format (ascii + dot), ast-emit, prolog-emit
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

ENTRY_CLASS="com.example.app.OrderService"
ENTRY_METHOD="processOrder"
ENTRY_SIG="<com.example.app.OrderService: java.lang.String processOrder(int)>"
TARGET_CLASS="com.example.app.JdbcOrderRepository"

# ── Phase 1: Foundation (buildcg + dump, done by setup) ─────────────

echo "Phase 1: Foundation (buildcg + dump)"

assert_file_contains "$OUT/callgraph.json" "callees" \
    "buildcg: callgraph has callees"

assert_json_contains "$OUT/dump-svc.json" \
    '.methods | map(.method) | any(. == "processOrder")' \
    "dump: processOrder found in OrderService"

# ── Phase 2: Forward trace pipeline ─────────────────────────────────

echo ""
echo "Phase 2: Forward trace pipeline"

run_xtrace "$OUT/fp-xtrace.json" "$OUT/fp-xtrace.stmt-ast.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS" --from-method "$ENTRY_METHOD" \
  

assert_json_field "$OUT/fp-xtrace.json" '.trace.method' "$ENTRY_METHOD" \
    "xtrace: root method is processOrder"
assert_json_contains "$OUT/fp-xtrace.json" '.trace.children | length > 0' \
    "xtrace: has callees"

$UV ftrace-expand-refs --input "$OUT/fp-xtrace.json" \
  --output "$OUT/fp-expanded.json"

assert_json_contains "$OUT/fp-expanded.json" '.trace.blocks | length > 0' \
    "ftrace-expand-refs: blocks present"

$UV ftrace-inter-slice --input "$OUT/fp-expanded.json" \
  --from "$ENTRY_CLASS" \
  --output "$OUT/fp-sliced.json"

assert_json_contains "$OUT/fp-sliced.json" '.trace | has("method")' \
    "ftrace-inter-slice: trace has method"
assert_json_contains "$OUT/fp-sliced.json" '.refIndex | type == "object"' \
    "ftrace-inter-slice: refIndex present"

$UV ftrace-semantic --input "$OUT/fp-sliced.json" \
  --output "$OUT/fp-semantic.json"

assert_json_contains "$OUT/fp-semantic.json" '.nodes | length > 0' \
    "ftrace-semantic: nodes present"
assert_json_contains "$OUT/fp-semantic.json" '.edges | length > 0' \
    "ftrace-semantic: edges present"

$UV ftrace-validate --input "$OUT/fp-semantic.json" \
  --output "$OUT/fp-validated.json"

assert_json_contains "$OUT/fp-validated.json" '.nodes | length > 0' \
    "ftrace-validate: passes through valid graph"

$UV ftrace-semantic-to-dot --input "$OUT/fp-semantic.json" \
  --output "$OUT/fp-trace.dot"

assert_file_contains "$OUT/fp-trace.dot" "digraph" \
    "ftrace-semantic-to-dot: outputs digraph"
assert_file_contains "$OUT/fp-trace.dot" "processOrder" \
    "ftrace-semantic-to-dot: contains processOrder"

# ── Phase 3: Backward trace pipeline ────────────────────────────────

echo ""
echo "Phase 3: Backward trace pipeline"

$UV rev-calltree \
  --call-graph "$OUT/callgraph.json" \
  --to-class "$TARGET_CLASS" \
  --to-line "$FIND_BY_ID_LINE" \
  > "$OUT/fp-rev-calltree.json"

assert_json_contains "$OUT/fp-rev-calltree.json" '.nodes | length > 0' \
    "rev-calltree: nodes present"
assert_json_contains "$OUT/fp-rev-calltree.json" '.calls | length > 0' \
    "rev-calltree: calls present"

$UV frames-print --input "$OUT/fp-rev-calltree.json" \
  --output "$OUT/fp-frames.txt"

assert_file_contains "$OUT/fp-frames.txt" "Target:" \
    "frames-print: prints Target header"
assert_file_contains "$OUT/fp-frames.txt" "JdbcOrderRepository" \
    "frames-print: contains target class"

$UV calltree-to-dot --input "$OUT/fp-rev-calltree.json" \
  --output "$OUT/fp-backward.dot"

assert_file_contains "$OUT/fp-backward.dot" "digraph" \
    "calltree-to-dot (backward): outputs digraph"

# ── Phase 4: Forward call tree pipeline ─────────────────────────────

echo ""
echo "Phase 4: Forward call tree pipeline"

$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/fp-fw-calltree.json"

assert_json_contains "$OUT/fp-fw-calltree.json" '.nodes | length > 0' \
    "fw-calltree: nodes present"
assert_json_contains "$OUT/fp-fw-calltree.json" '.calls | length > 0' \
    "fw-calltree: calls present"

$UV calltree-print --input "$OUT/fp-fw-calltree.json" \
  > "$OUT/fp-calltree-ascii.txt"

assert_file_contains "$OUT/fp-calltree-ascii.txt" "$ENTRY_METHOD" \
    "calltree-print: contains processOrder"

$UV calltree-to-dot --input "$OUT/fp-fw-calltree.json" \
  --output "$OUT/fp-fw-calltree.dot"

assert_file_contains "$OUT/fp-fw-calltree.dot" "digraph" \
    "calltree-to-dot (forward): outputs digraph"

# ── Phase 5: Data dependency pipeline ───────────────────────────────

echo ""
echo "Phase 5: Data dependency pipeline"

cat "$OUT/fp-fw-calltree.json" \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/fp-ddg-artifact.json"

assert_json_contains "$OUT/fp-ddg-artifact.json" '.ddg.nodes | length > 0' \
    "ddg-inter-cfg: ddg nodes present"
assert_json_contains "$OUT/fp-ddg-artifact.json" '.ddg.edges | length > 0' \
    "ddg-inter-cfg: ddg edges present"

$B ddg-slice \
  --input "$OUT/fp-ddg-artifact.json" \
  --output "$OUT/fp-ddg-slice.json" \
  --method "$ENTRY_SIG" \
  --local-var "i0" 2>/dev/null

assert_json_contains "$OUT/fp-ddg-slice.json" \
    '.seed | has("method") and has("local_var")' \
    "ddg-slice: seed present"
assert_json_contains "$OUT/fp-ddg-slice.json" '.nodes | type == "array"' \
    "ddg-slice: nodes array present"

$UV ddg-format --ascii --input "$OUT/fp-ddg-slice.json" \
  -o "$OUT/fp-ddg-ascii.txt"

# ASCII output exists and is non-empty
test -s "$OUT/fp-ddg-ascii.txt" && pass "ddg-format --ascii: non-empty output" \
  || fail "ddg-format --ascii: non-empty output" "file is empty or missing"

$UV ddg-format --dot --input "$OUT/fp-ddg-slice.json" \
  -o "$OUT/fp-ddg-slice.dot"

assert_file_contains "$OUT/fp-ddg-slice.dot" "digraph" \
    "ddg-format --dot: outputs digraph"

# ── Phase 6: AST + Prolog pipeline ─────────────────────────────────

echo ""
echo "Phase 6: AST + Prolog pipeline"

$UV ast-emit \
  --calltree "$OUT/fp-fw-calltree.json" \
  --source-dir "$FIXTURE/src" \
  --output "$OUT/fp-ast.json" 2>/dev/null

assert_json_contains "$OUT/fp-ast.json" '.classes | length > 0' \
    "ast-emit: classes present"

$UV prolog-emit \
  --cfg "$OUT/fp-expanded.json" \
  --ddg "$OUT/fp-ddg-artifact.json" \
  --ast "$OUT/fp-ast.json" \
  --output "$OUT/fp-facts.pl" 2>/dev/null

assert_file_contains "$OUT/fp-facts.pl" "method_id(" \
    "prolog-emit: emits method_id facts"
assert_file_contains "$OUT/fp-facts.pl" "class_id(" \
    "prolog-emit: emits class_id facts"

report
