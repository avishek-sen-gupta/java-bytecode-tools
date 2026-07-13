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

# Every REACHABLE call site's line must be a real line of its caller's blocks.
#
# Restricted to children that have a callSiteStmtId, and that restriction is the point: an
# UNREACHABLE call site (statement in no block -- see test_unreachable_call_sites.sh) carries a
# genuine source line whose statement appears in NO block, so its line is legitimately absent
# from blocks[].stmts[].line. Asserting over ALL children instead would be asserting that
# unreachable code does not exist -- which is the assumption that hid this whole class of bug.
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        . as $e
        | ([$e.value.blocks[].stmts[].line] | unique) as $lines
        | [$e.value.children[]? | select(.callSiteStmtId != null and .callSiteLine != null)
           | .callSiteLine]
          | all(. as $l | $lines | index($l) != null))' \
    "every REACHABLE callSiteLine is a real line of the caller's blocks"

# Exactly one drilldown edge per child that has a callSiteStmtId, none for stmtId-less ones.
# callSiteLine and callSiteStmtId are INDEPENDENT: a child may carry a callSiteStmtId with no
# callSiteLine (synthetic/bridge statement that IS in a block -- the block is known, so a
# drilldown edge is still emitted) or a callSiteLine with no callSiteStmtId (statement in NO
# block -- unreachable code, e.g. a catch handler the block graph never reaches; SootUp's
# getStmts(), which buildcg walks, is a superset of getBlocksSorted(), which cfg-index builds
# blocks from). Only callSiteStmtId determines whether a drilldown edge exists, because that is
# what identifies the block.
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        ([.value.children[]? | select(.callSiteStmtId != null)] | length) as $withstmtid
        | ([.value.edges[]? | select(.kind == "drilldown")] | length) as $dd
        | $dd == $withstmtid)' \
    "drilldown edge count equals number of children with a callSiteStmtId"

# Same invariant, in aggregate across the whole refIndex.
assert_json_contains "$OUT/cfg-index.json" \
    '([.refIndex[].children[]? | select(.callSiteStmtId != null)] | length) as $withstmtid
      | ([.refIndex[].edges[]? | select(.kind == "drilldown")] | length) as $dd
      | $withstmtid == $dd' \
    "total drilldown edges equal total children with a callSiteStmtId"

# CallSiteFixture.sameLineTwice: two invokes of trim() on ONE line -- a call site is an invoke
# STATEMENT, not a (callee, line) pair. Must yield TWO children, distinguishable only by
# callSiteStmtId (both share the same callSiteLine).
CALLER2='<com.example.app.CallSiteFixture: java.lang.String sameLineTwice(java.lang.String,java.lang.String)>'
N2=$(jq --arg c "$CALLER2" \
    '[.refIndex[$c].children[] | select(.methodSignature | contains("trim"))] | length' \
    "$OUT/cfg-index.json")
if [ "$N2" -eq 2 ]; then
    pass "two invokes of the same callee on one line yield two children ($N2)"
else
    fail "same-line repeat call sites are still collapsed" "expected 2 trim() children, got $N2"
fi

DISTINCT_STMT_IDS=$(jq --arg c "$CALLER2" \
    '[.refIndex[$c].children[] | select(.methodSignature | contains("trim")) | .callSiteStmtId] | unique | length' \
    "$OUT/cfg-index.json")
if [ "$DISTINCT_STMT_IDS" -eq 2 ]; then
    pass "the two trim() children have distinct callSiteStmtId ($DISTINCT_STMT_IDS)"
else
    fail "trim() children do not have distinct callSiteStmtId" "expected 2 distinct ids, got $DISTINCT_STMT_IDS"
fi

# CallSiteFixture.forEachHeader: iterator()/hasNext()/next() share one line but live in
# different blocks, so their drilldown edges must originate from different fromBlocks.
CALLER3='<com.example.app.CallSiteFixture: int forEachHeader(java.util.List)>'
DISTINCT_FROM_BLOCKS=$(jq --arg c "$CALLER3" \
    '[.refIndex[$c].edges[] | select(.kind == "drilldown") | .fromBlock] | unique | length' \
    "$OUT/cfg-index.json")
if [ "$DISTINCT_FROM_BLOCKS" -gt 1 ]; then
    pass "for-each header drilldown edges come from different blocks ($DISTINCT_FROM_BLOCKS)"
else
    fail "for-each header drilldown edges all hang off one block" "expected > 1 distinct fromBlock, got $DISTINCT_FROM_BLOCKS"
fi

report
