#!/usr/bin/env bash
# Test: the call site is the unit -- a callee called twice yields two children,
# each with its own real line, and every callSiteLine is a real line of the caller.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-index: the call site is the model's unit"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(type == "array")] | length > 0' \
    "callsites values are line LISTS, not scalars"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(length > 1)] | length > 0' \
    "at least one callee is recorded at more than one line"

# NestedExceptionService.nestedHandle calls println at two distinct lines
CALLER='<com.example.app.NestedExceptionService: void nestedHandle(int)>'
N=$(jq --arg c "$CALLER" \
    '[.refIndex[$c].children[] | select(.methodSignature | contains("println"))] | length' \
    "$OUT/cfg-index.json")
if [ "$N" -ge 2 ]; then
    pass "a callee called from two lines yields two children ($N)"
else
    fail "call sites are still collapsed" "expected >= 2 println children, got $N"
fi

# every callSiteLine must be a real line of its caller's body
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        . as $e
        | ([$e.value.blocks[].stmts[].line] | unique) as $lines
        | [$e.value.children[]? | select(.callSiteLine != null) | .callSiteLine]
          | all(. as $l | $lines | index($l) != null))' \
    "every callSiteLine is a real line of the caller"

# one drilldown edge per child that has a line
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        ([.value.children[]? | select(.callSiteLine != null)] | length) as $withline
        | ([.value.edges[]? | select(.kind == "drilldown")] | length) as $dd
        | $withline == $dd)' \
    "one drilldown edge per child with a line, none for line-less ones"

report
