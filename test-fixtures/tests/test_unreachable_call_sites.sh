#!/usr/bin/env bash
# Test: a call site whose statement is in NO basic block.
#
# This branch -- callSiteLine present, callSiteStmtId ABSENT -- is explicitly coded for,
# explicitly documented, and until now was exercised by ZERO tests. It appeared only on real
# corpora (8 call sites on jdtcore, all in Main.relocalize). The one time it was got wrong
# (a guard turned into a throw), the ENTIRE suite passed and cfg-index died on jdtcore.
#
# The shape is a catch-and-rethrow: SootUp's linearised statement list is a superset of its
# reachable block graph, so the handler's statements exist but belong to no block. With no
# block there is no statement id, and nowhere honest to hang a drilldown edge.
#
# "Has no callSiteStmtId" and "is unreachable" are THE SAME FACT. The line is independent of
# it and is still real: these children carry a genuine callSiteLine.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-root: a call site whose statement is in no basic block"

SIG='<com.example.app.UnreachableCallSiteFixture: void relocalizeLike()>'

# The try body's calls ARE reachable: they have ids.
assert_json_contains "$OUT/callgraph.json" \
    "[.callsites[\"$SIG\"][] | .[] | select(has(\"stmtId\"))] | length >= 2" \
    "reachable call sites in the try body carry a stmtId"

# The catch handler's calls are NOT: no block, so no id.
assert_json_contains "$OUT/callgraph.json" \
    "[.callsites[\"$SIG\"][] | .[] | select(has(\"stmtId\") | not)] | length >= 2" \
    "unreachable call sites carry NO stmtId (an omitted key, not \"\")"

# ...but they DO have a real line. The two fields are independent.
assert_json_contains "$OUT/callgraph.json" \
    "[.callsites[\"$SIG\"][] | .[] | select((has(\"stmtId\") | not) and .line > 0)] | length >= 2" \
    "an unreachable call site still carries a REAL line (line and stmtId are independent)"

# Root at relocalizeLike (so SIG is the trace root, not a refIndex entry).
run_cfg_root "$OUT/unreachable-rooted.json" \
    --from com.example.app.UnreachableCallSiteFixture \
    --from-method relocalizeLike \
    2>/dev/null

# cfg-root records a child for it -- it is a real call, it just cannot be drilled into.
NO_ID=$(jq \
    '[.trace.children[] | select(.callSiteStmtId == null and .callSiteLine > 0)] | length' \
    "$OUT/unreachable-rooted.json")
if [ "$NO_ID" -ge 2 ]; then
    pass "cfg-root emits a child with a line and NO callSiteStmtId ($NO_ID)"
else
    fail "the unreachable-call-site branch is not exercised" \
        "expected >= 2 children with a line and no stmtId, got $NO_ID"
fi

# THE invariant: drilldown edges == children WITH a stmtId. Not children with a line.
WITH_ID=$(jq \
    '[.trace.children[] | select(.callSiteStmtId != null)] | length' "$OUT/unreachable-rooted.json")
DRILL=$(jq \
    '[.trace.edges[]? | select(.kind == "drilldown")] | length' "$OUT/unreachable-rooted.json")

if [ "$WITH_ID" -eq "$DRILL" ]; then
    pass "drilldown edges == children with a callSiteStmtId ($DRILL), NOT children with a line"
else
    fail "drilldown-edge invariant broken in the presence of unreachable call sites" \
        "children with stmtId=$WITH_ID but drilldown edges=$DRILL"
fi

report
