#!/usr/bin/env bash
# Test: the call site is the unit -- a callee called twice yields two children,
# each with its own real line, and every callSiteLine is a real line of the caller.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-root: the call site is the model's unit"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(type == "array")] | length > 0' \
    "callsites values are line LISTS, not scalars"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(length > 1)] | length > 0' \
    "at least one callee is recorded at more than one line"

# NestedExceptionService.nestedHandle calls println at two distinct lines. It is the root of
# its own rooted envelope, so its own children live in .trace, not .refIndex.
run_cfg_root "$OUT/nested-rooted.json" \
    --from com.example.app.NestedExceptionService \
    --from-method nestedHandle \
    2>/dev/null

N=$(jq \
    '[.trace.children[] | select(.methodSignature | contains("println"))] | length' \
    "$OUT/nested-rooted.json")
if [ "$N" -ge 2 ]; then
    pass "a callee called from two lines yields two children ($N)"
else
    fail "call sites are still collapsed" "expected >= 2 println children, got $N"
fi

# Root at OrderController.handleGet for the whole-index invariants below. Combine trace +
# refIndex into one map -- the invariants must hold over the full reachable set, not just the
# non-root entries.
run_cfg_root "$OUT/ctrl-rooted.json" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    2>/dev/null
jq '{(.trace.methodSignature): .trace} + .refIndex' "$OUT/ctrl-rooted.json" \
    > "$OUT/ctrl-combined.json"

# Every REACHABLE call site's line must be a real line of its caller's blocks.
#
# Restricted to children that have a callSiteStmtId, and that restriction is the point: an
# UNREACHABLE call site (statement in no block -- see test_unreachable_call_sites.sh) carries a
# genuine source line whose statement appears in NO block, so its line is legitimately absent
# from blocks[].stmts[].line. Asserting over ALL children instead would be asserting that
# unreachable code does not exist -- which is the assumption that hid this whole class of bug.
assert_json_contains "$OUT/ctrl-combined.json" \
    'to_entries | all(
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
# getStmts(), which buildcg walks, is a superset of getBlocksSorted(), which cfg-root builds
# blocks from). Only callSiteStmtId determines whether a drilldown edge exists, because that is
# what identifies the block.
assert_json_contains "$OUT/ctrl-combined.json" \
    'to_entries | all(
        ([.value.children[]? | select(.callSiteStmtId != null)] | length) as $withstmtid
        | ([.value.edges[]? | select(.kind == "drilldown")] | length) as $dd
        | $dd == $withstmtid)' \
    "drilldown edge count equals number of children with a callSiteStmtId"

# Same invariant, in aggregate across the whole reachable set.
assert_json_contains "$OUT/ctrl-combined.json" \
    '([.[].children[]? | select(.callSiteStmtId != null)] | length) as $withstmtid
      | ([.[].edges[]? | select(.kind == "drilldown")] | length) as $dd
      | $withstmtid == $dd' \
    "total drilldown edges equal total children with a callSiteStmtId"

# CallSiteFixture.sameLineTwice: two invokes of trim() on ONE line -- a call site is an invoke
# STATEMENT, not a (callee, line) pair. Must yield TWO children, distinguishable only by
# callSiteStmtId (both share the same callSiteLine).
run_cfg_root "$OUT/samelinetwice-rooted.json" \
    --from com.example.app.CallSiteFixture \
    --from-method sameLineTwice \
    2>/dev/null

N2=$(jq \
    '[.trace.children[] | select(.methodSignature | contains("trim"))] | length' \
    "$OUT/samelinetwice-rooted.json")
if [ "$N2" -eq 2 ]; then
    pass "two invokes of the same callee on one line yield two children ($N2)"
else
    fail "same-line repeat call sites are still collapsed" "expected 2 trim() children, got $N2"
fi

DISTINCT_STMT_IDS=$(jq \
    '[.trace.children[] | select(.methodSignature | contains("trim")) | .callSiteStmtId] | unique | length' \
    "$OUT/samelinetwice-rooted.json")
if [ "$DISTINCT_STMT_IDS" -eq 2 ]; then
    pass "the two trim() children have distinct callSiteStmtId ($DISTINCT_STMT_IDS)"
else
    fail "trim() children do not have distinct callSiteStmtId" "expected 2 distinct ids, got $DISTINCT_STMT_IDS"
fi

# CallSiteFixture.forEachHeader: iterator()/hasNext()/next() share one line but live in
# different blocks, so their drilldown edges must originate from different fromBlocks.
run_cfg_root "$OUT/foreach-rooted.json" \
    --from com.example.app.CallSiteFixture \
    --from-method forEachHeader \
    2>/dev/null

DISTINCT_FROM_BLOCKS=$(jq \
    '[.trace.edges[] | select(.kind == "drilldown") | .fromBlock] | unique | length' \
    "$OUT/foreach-rooted.json")
if [ "$DISTINCT_FROM_BLOCKS" -gt 1 ]; then
    pass "for-each header drilldown edges come from different blocks ($DISTINCT_FROM_BLOCKS)"
else
    fail "for-each header drilldown edges all hang off one block" "expected > 1 distinct fromBlock, got $DISTINCT_FROM_BLOCKS"
fi

report
