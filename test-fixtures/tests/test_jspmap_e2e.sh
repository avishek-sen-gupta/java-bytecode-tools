#!/usr/bin/env bash
# Test: jspmap, fed REAL buildcg output, produces a well-formed flat graph.
#
# jspmap was tested only against hand-written fixtures, never against real upstream output --
# and a fixture agrees with whatever shape you wrote into it. jspmap delegates straight to
# calltree's build_graph, so it inherits the call-site model.
#
# The JSP binds an EL action to CallSiteFixture.sameLineTwiceAction, which invokes trim() TWICE on
# ONE source line. Two invokes on one line are distinguishable ONLY by callSiteStmtId: if the
# collapse ever comes back, exactly this assertion breaks.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "jspmap: real buildcg output, every call site carried through"

JSP_DIR="$FIXTURE/jsp"
cd "$REPO_ROOT/python" || exit 1

JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$JSP_DIR" \
    --beans "$JSP_DIR/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$CP" \
    --on-unresolved skip \
    --output "$OUT/jspmap.json" 2>/dev/null

if [ ! -s "$OUT/jspmap.json" ]; then
    fail "jspmap must produce output from a real callgraph.json" "output is empty"
    report
fi

pass "jspmap runs end-to-end and produces a non-empty flat graph"

assert_json_contains "$OUT/jspmap.json" \
    '.nodes | length > 0' \
    "flat graph has nodes"

assert_json_contains "$OUT/jspmap.json" \
    '.calls | length > 0' \
    "flat graph has edges"

assert_json_contains "$OUT/jspmap.json" \
    '.metadata.tool == "jspmap"' \
    "metadata.tool is jspmap"

# The EL action #{callSiteFixture.sameLineTwiceAction} must reach the bean method through the CG
assert_json_contains "$OUT/jspmap.json" \
    '[.calls[] | select(.to | contains("sameLineTwiceAction"))] | length > 0' \
    "the EL action reaches the bean method through the real call graph"

# sameLineTwiceAction calls trim twice on ONE source line — both call sites must survive
TRIM=$(jq '[.calls[] | select(.to | contains("trim"))] | length' "$OUT/jspmap.json")
if [ "$TRIM" -ge 2 ]; then
    pass "both same-line call sites survive the JSP -> bean -> callee walk ($TRIM)"
else
    fail "jspmap collapsed a call site" "expected >= 2 trim edges, got $TRIM"
fi
DISTINCT=$(jq '[.calls[] | select(.to | contains("trim")) | .callSiteStmtId] | unique | length' \
    "$OUT/jspmap.json")
if [ "$DISTINCT" -ge 2 ]; then
    pass "the two same-line call sites carry DISTINCT callSiteStmtIds ($DISTINCT)"
else
    fail "same-line call sites are indistinguishable" \
        "expected >= 2 distinct callSiteStmtId, got $DISTINCT"
fi

report
