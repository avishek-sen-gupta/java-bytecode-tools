#!/usr/bin/env bash
# Test: cfg-root --from handles exception traps and clusters.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "cfg-root --from (exception handling)"

run_cfg_root "$OUT/exception.json" \
  --from com.example.app.ExceptionService --from-method handleException \
  2>/dev/null

assert_json_field "$OUT/exception.json" '.trace.method' 'handleException' \
    "method name"

assert_json_contains "$OUT/exception.json" \
    '.trace.traps | length == 2' \
    "has 2 traps (catch + finally)"

assert_json_contains "$OUT/exception.json" \
    '.trace.traps[] | select(.type | contains("RuntimeException")) | .handlerBlocks | length == 4' \
    "RuntimeException handler has 4 blocks (excludes method return)"

assert_json_contains "$OUT/exception.json" \
    '.trace.traps[] | select(.type | contains("Throwable")) | .handlerBlocks | length == 2' \
    "Throwable (finally) handler has 2 blocks (exception-path + inlined normal-path)"

assert_json_contains "$OUT/exception.json" \
    '.trace.traps[] | select(.type | contains("Throwable")) | .coveredBlocks | length > 5' \
    "Throwable (finally) trap covers multiple blocks"

# Gap-fill: intermediate blocks must appear — RuntimeException coveredBlocks must have ≥ 7 entries
# (the raw trap range has 5 blocks; gap-fill adds the 2 intermediate blocks on line 9)
assert_json_contains "$OUT/exception.json" \
    '.trace.traps[] | select(.type | contains("RuntimeException")) | .coveredBlocks | length >= 7' \
    "gap-fill: RuntimeException coveredBlocks has ≥ 7 entries (2 intermediate blocks added)"

# Normal-path finally (blocks[13]) must NOT be in any trap's coveredBlocks
assert_json_contains "$OUT/exception.json" \
    '.trace.blocks[13].id as $b13 | [.trace.traps[].coveredBlocks[] | select(. == $b13)] | length == 0' \
    "blocks[13] (normal-path finally) not in any coveredBlocks"

# blocks[13] (inlined finally) should be in Throwable's handlerBlocks
assert_json_contains "$OUT/exception.json" \
    '.trace.blocks[13].id as $b13 | .trace.traps[] | select(.type | contains("Throwable")) | .handlerBlocks | index($b13)' \
    "blocks[13] (inlined finally) in Throwable handlerBlocks"

# blocks[0] is the method preamble (before the try body) and must NOT be in any trap's coveredBlocks
assert_json_contains "$OUT/exception.json" \
    '.trace.blocks[0].id as $b0 | [.trace.traps[].coveredBlocks[] | select(. == $b0)] | length == 0' \
    "blocks[0] (pre-try preamble) must not be in any coveredBlocks"

# blocks[1] is the first block of the try body (JIfStmt i<=0) and must be in every trap's coveredBlocks
assert_json_contains "$OUT/exception.json" \
    '.trace.blocks[1].id as $b1 | [.trace.traps[] | select(.coveredBlocks | contains([$b1]))] | length == 2' \
    "blocks[1] (first try block) in coveredBlocks of both traps"

# Pipeline: raw → semantic → dot
$UV xtrace-semantic --input "$OUT/exception.json" --output "$OUT/exception-semantic.json" 2>/dev/null

assert_json_contains "$OUT/exception-semantic.json" \
    '.nodes | length > 0' \
    "semantic graph has nodes"

assert_json_contains "$OUT/exception-semantic.json" \
    '.clusters | length == 4' \
    "semantic graph has 4 clusters (2 traps x try+handler)"

$UV xtrace-semantic-to-dot --input "$OUT/exception-semantic.json" --output "$OUT/exception.dot" 2>/dev/null

assert_file_contains "$OUT/exception.dot" "digraph" \
    "DOT output is a digraph"

report
