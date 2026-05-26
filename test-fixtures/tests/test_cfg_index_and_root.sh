#!/usr/bin/env bash
# Test: cfg-index + cfg-root pipeline produces a rooted CFG consumable by xtrace-slice.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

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

report
