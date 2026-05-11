#!/usr/bin/env bash
# Test: ftrace-expand-refs + ftrace-inter-slice pipeline (expand-first order).
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "ftrace-expand-refs + ftrace-inter-slice pipeline"

# Generate a trace that has refs
run_xtrace "$OUT/complex.json" "$OUT/complex.stmt-ast.json" \
  --call-graph "$OUT/callgraph.json" \
  --from com.example.app.ComplexService --from-method entryMethod \
  

# Expand refs first (correct order: expand before slice)
$UV ftrace-expand-refs --input "$OUT/complex.json" \
  --output "$OUT/expanded.json"

# Slice out handleException from expanded trace
$UV ftrace-inter-slice --input "$OUT/expanded.json" \
  --from com.example.app.ExceptionService \
  --output "$OUT/sliced.json"

assert_json_field "$OUT/sliced.json" '.trace.method' 'handleException' \
    "sliced root method"

assert_json_contains "$OUT/sliced.json" \
    '.trace.blocks | length > 0' \
    "has blocks (expand-first preserves full bodies)"

assert_json_contains "$OUT/sliced.json" \
    '.trace.traps | length == 2' \
    "has traps"

assert_json_contains "$OUT/sliced.json" \
    '.trace.traps[] | select(.type | contains("RuntimeException")) | .handlerBlocks | length == 4' \
    "RuntimeException handler has 4 blocks (no normal-flow leakage)"

# --to only: prune from trace root to target class
$UV ftrace-inter-slice --input "$OUT/expanded.json" \
  --to com.example.app.ExceptionService \
  --output "$OUT/sliced-to.json"

assert_json_contains "$OUT/sliced-to.json" \
    '.trace | .class == "com.example.app.ComplexService"' \
    "--to: trace root is ComplexService (trace root)"

assert_json_contains "$OUT/sliced-to.json" \
    '.trace.children | length == 1' \
    "--to: one path reaches ExceptionService"

assert_json_contains "$OUT/sliced-to.json" \
    '.trace.children[0] | .class == "com.example.app.ExceptionService"' \
    "--to: child is ExceptionService"

assert_json_contains "$OUT/sliced-to.json" \
    '.trace.children[0].children | length == 0' \
    "--to: ExceptionService is a leaf (children stripped)"

assert_json_contains "$OUT/sliced-to.json" \
    '.refIndex | type == "object"' \
    "--to: refIndex present"

# --from + --to: find subtree at --from, prune to paths reaching --to
$UV ftrace-inter-slice --input "$OUT/expanded.json" \
  --from com.example.app.ComplexService \
  --to com.example.app.ExceptionService \
  --output "$OUT/sliced-from-to.json"

assert_json_contains "$OUT/sliced-from-to.json" \
    '.trace | .class == "com.example.app.ComplexService"' \
    "--from+--to: trace root is ComplexService"

assert_json_contains "$OUT/sliced-from-to.json" \
    '.trace.children[0] | .class == "com.example.app.ExceptionService"' \
    "--from+--to: child is ExceptionService"

assert_json_contains "$OUT/sliced-from-to.json" \
    '.trace.children[0].children | length == 0' \
    "--from+--to: ExceptionService is a leaf (children stripped)"

assert_json_contains "$OUT/sliced-from-to.json" \
    '.refIndex | type == "object"' \
    "--from+--to: refIndex present"

# Full pipeline: sliced → semantic → dot
$UV ftrace-semantic --input "$OUT/sliced.json" --output "$OUT/sliced-semantic.json"

assert_json_contains "$OUT/sliced-semantic.json" \
    '.nodes | length > 0' \
    "sliced semantic graph has nodes"

$UV ftrace-semantic-to-dot --input "$OUT/sliced-semantic.json" --output "$OUT/sliced-pipeline.dot"

assert_file_contains "$OUT/sliced-pipeline.dot" "digraph" \
    "sliced DOT output is a digraph"

# Fully piped: cat | expand-refs | slice | semantic | to-dot (all stdin/stdout)
cat "$OUT/complex.json" \
  | $UV ftrace-expand-refs \
  | $UV ftrace-inter-slice --from com.example.app.ExceptionService \
  | $UV ftrace-semantic \
  | $UV ftrace-semantic-to-dot > "$OUT/piped.dot"

assert_file_contains "$OUT/piped.dot" "digraph" \
    "piped pipeline produces a digraph"

assert_file_contains "$OUT/piped.dot" "handleException" \
    "piped pipeline DOT contains handleException"

# End-to-end piped: xtrace | expand-refs | slice | semantic | to-dot (no intermediate files)
run_xtrace "$OUT/e2e-piped-trace.json" "$OUT/e2e-piped.stmt-ast.json" \
  --call-graph "$OUT/callgraph.json" \
  --from com.example.app.ComplexService --from-method entryMethod

cat "$OUT/e2e-piped-trace.json" \
  | $UV ftrace-expand-refs \
  | $UV ftrace-inter-slice --from com.example.app.ExceptionService \
  | $UV ftrace-semantic \
  | $UV ftrace-semantic-to-dot > "$OUT/e2e-piped.dot"

assert_file_contains "$OUT/e2e-piped.dot" "digraph" \
    "e2e piped from xtrace produces a digraph"

assert_file_contains "$OUT/e2e-piped.dot" "handleException" \
    "e2e piped from xtrace contains handleException"

# ── expand-first pipeline (correct order) ───────────────────────────────────
#
# OrderController.handleGet traces to OrderService.processOrder as a ref node.
# Ref nodes have null lineStart/lineEnd in the raw xtrace output, so --to-line
# fails on the raw trace. Expanding refs first populates line info on every
# node, making --to-line work correctly.

run_xtrace "$OUT/ctrl-trace.json" "$OUT/ctrl-trace.stmt-ast.json" \
    --call-graph "$OUT/callgraph.json" \
    --from com.example.app.OrderController --from-method handleGet

# Verify that --to-line fails on the raw trace (ref node has null lineStart/lineEnd)
if $UV ftrace-inter-slice --input "$OUT/ctrl-trace.json" \
       --to com.example.app.OrderService \
       --to-line "$PROCESS_LINE" \
       --output /dev/null 2>/dev/null; then
    fail "--to-line on raw trace should fail for ref nodes" "unexpectedly succeeded"
else
    pass "--to-line on raw trace fails for ref node with null line info"
fi

# Expand refs first, then slice with --to-line
$UV ftrace-expand-refs --input "$OUT/ctrl-trace.json" \
    --output "$OUT/ctrl-expanded.json"

$UV ftrace-inter-slice --input "$OUT/ctrl-expanded.json" \
    --to com.example.app.OrderService \
    --to-line "$PROCESS_LINE" \
    --output "$OUT/ctrl-sliced-toline.json"

assert_json_contains "$OUT/ctrl-sliced-toline.json" \
    '.trace.children[0].class == "com.example.app.OrderService"' \
    "expand-first: --to-line finds OrderService ref node after expansion"

assert_json_contains "$OUT/ctrl-sliced-toline.json" \
    '.trace.children[0].lineStart != null' \
    "expand-first: matched ref node has lineStart populated after expansion"

assert_json_contains "$OUT/ctrl-sliced-toline.json" \
    ".sliceParams.toLine == $PROCESS_LINE" \
    "expand-first: sliceParams.toLine recorded correctly"

# Piped: xtrace | expand-refs | inter-slice (recommended order)
run_xtrace "$OUT/ctrl-piped-trace.json" "$OUT/ctrl-piped-trace.stmt-ast.json" \
    --call-graph "$OUT/callgraph.json" \
    --from com.example.app.OrderController --from-method handleGet

cat "$OUT/ctrl-piped-trace.json" \
  | $UV ftrace-expand-refs \
  | $UV ftrace-inter-slice \
      --to com.example.app.OrderService \
      --to-line "$PROCESS_LINE" \
      --output "$OUT/ctrl-piped-toline.json"

assert_json_contains "$OUT/ctrl-piped-toline.json" \
    '.trace.children[0].class == "com.example.app.OrderService"' \
    "piped expand-first: xtrace | expand-refs | inter-slice --to-line works end-to-end"

report
