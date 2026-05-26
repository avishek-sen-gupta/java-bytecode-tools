#!/usr/bin/env bash
# Test: cfg-index + cfg-root pipeline produces a rooted CFG consumable by xtrace-slice.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "cfg-index + cfg-root pipeline"

# Step 1: Build cfg-index from the call graph
$B cfg-index \
  --call-graph "$OUT/callgraph.json" \
  --cfg-output "$OUT/cfg-index.json" \
  2>/dev/null

assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | length > 0' \
    "cfg-index has non-empty refIndex"

assert_json_contains "$OUT/cfg-index.json" \
    'has("trace") | not' \
    "cfg-index has no trace key"

assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(.value | has("blocks"))' \
    "all refIndex entries have blocks"

# Step 2: Root the index at OrderService.processOrder
$UV cfg-root \
  --input "$OUT/cfg-index.json" \
  --from com.example.app.OrderService \
  --from-method processOrder \
  --output "$OUT/rooted.json" \
  2>/dev/null

assert_json_field "$OUT/rooted.json" \
    '.trace.class' \
    'com.example.app.OrderService' \
    "rooted trace class"

assert_json_field "$OUT/rooted.json" \
    '.trace.method' \
    'processOrder' \
    "rooted trace method"

assert_json_contains "$OUT/rooted.json" \
    '.trace.blocks | length > 0' \
    "rooted trace has blocks"

assert_json_contains "$OUT/rooted.json" \
    '.refIndex | length > 0' \
    "rooted refIndex is non-empty"

# Step 3: Pass rooted output through xtrace-slice (unchanged tool)
$UV xtrace-slice \
  --input "$OUT/rooted.json" \
  --expand-refs \
  --output "$OUT/sliced.json" \
  2>/dev/null

assert_json_field "$OUT/sliced.json" \
    '.trace.class' \
    'com.example.app.OrderService' \
    "sliced trace class"

assert_json_contains "$OUT/sliced.json" \
    '.trace.blocks | length > 0' \
    "sliced trace has blocks"

# ── inter-slice: --from + --to ───────────────────────────────────────────────
# Root at ComplexService.entryMethod, then slice paths reaching ExceptionService.

$UV cfg-root \
  --input "$OUT/cfg-index.json" \
  --from com.example.app.ComplexService \
  --from-method entryMethod \
  --output "$OUT/complex-rooted.json" \
  2>/dev/null

$UV xtrace-slice --expand-refs \
  --input "$OUT/complex-rooted.json" \
  --from com.example.app.ComplexService \
  --to com.example.app.ExceptionService \
  --output "$OUT/complex-sliced.json"

assert_json_contains "$OUT/complex-sliced.json" \
    '.trace.class == "com.example.app.ComplexService"' \
    "--from+--to: trace root is ComplexService"

assert_json_contains "$OUT/complex-sliced.json" \
    '.trace.children[0].class == "com.example.app.ExceptionService"' \
    "--from+--to: child is ExceptionService"

assert_json_contains "$OUT/complex-sliced.json" \
    '.trace.children[0].children | length == 0' \
    "--from+--to: ExceptionService is a leaf"

# Continue the same slice through ftrace-semantic → ftrace-semantic-to-dot
$UV ftrace-semantic \
  --input "$OUT/complex-sliced.json" \
  --output "$OUT/complex-semantic.json"

assert_json_contains "$OUT/complex-semantic.json" \
    '.nodes | length > 0' \
    "ftrace-semantic: has nodes"

$UV ftrace-semantic-to-dot \
  --input "$OUT/complex-semantic.json" \
  --output "$OUT/complex-semantic.dot"

assert_file_contains "$OUT/complex-semantic.dot" "digraph" \
    "ftrace-semantic-to-dot: produces a digraph"

assert_file_contains "$OUT/complex-semantic.dot" "ExceptionService" \
    "ftrace-semantic-to-dot: ExceptionService appears in graph"

# ── inter-slice with --to-line ───────────────────────────────────────────────
# Root at OrderController.handleGet, expand refs, then slice to OrderService.processOrder
# at a specific line (requires expand-refs so lineStart/lineEnd are populated on ref nodes).

$UV cfg-root \
  --input "$OUT/cfg-index.json" \
  --from com.example.app.OrderController \
  --from-method handleGet \
  --output "$OUT/ctrl-rooted.json" \
  2>/dev/null

$UV xtrace-slice --expand-refs \
  --input "$OUT/ctrl-rooted.json" \
  --to com.example.app.OrderService \
  --to-line "$PROCESS_LINE" \
  --output "$OUT/ctrl-toline.json"

assert_json_contains "$OUT/ctrl-toline.json" \
    '.trace.children[0].class == "com.example.app.OrderService"' \
    "--to-line: OrderService is child"

assert_json_contains "$OUT/ctrl-toline.json" \
    ".sliceParams.toLine == $PROCESS_LINE" \
    "--to-line: sliceParams.toLine recorded"

report
