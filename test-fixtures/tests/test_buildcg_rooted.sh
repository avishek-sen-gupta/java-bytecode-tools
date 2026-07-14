#!/usr/bin/env bash
# Test: buildcg --from seeds CHA from a single root, and the artifact is self-describing.
#
# A root-seeded callgraph.json has the SAME schema as a whole-program one but answers FEWER
# questions. Fed a query it cannot answer it would return well-formed, plausible, SILENTLY
# TRUNCATED output -- the trap that got the optional --call-graph fallback deleted. It must
# fail LOUDLY instead, and this test asserts the failure, not merely "no crash".
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "buildcg: root-seeded CHA"

ROOT_CLS="com.example.app.OrderService"
ROOT_METHOD="processOrder"

$B buildcg --from "$ROOT_CLS" --from-method "$ROOT_METHOD" --output "$OUT/rooted-cg.json"

assert_json_contains "$OUT/rooted-cg.json" \
    '.seededFrom | length == 1' \
    "rooted buildcg records its seed root in seededFrom"

assert_json_contains "$OUT/rooted-cg.json" \
    '.seededFrom[0] | contains("processOrder")' \
    "seededFrom names the actual root"

assert_json_contains "$OUT/callgraph.json" \
    'has("seededFrom") | not' \
    "whole-program buildcg has NO seededFrom (absent = whole-program)"

ROOTED=$(jq '.callees | length' "$OUT/rooted-cg.json")
WHOLE=$(jq '.callees | length' "$OUT/callgraph.json")
if [ "$ROOTED" -lt "$WHOLE" ] && [ "$ROOTED" -gt 0 ]; then
    pass "rooted graph is a strict, non-empty subset ($ROOTED of $WHOLE callers)"
else
    fail "rooted graph is not a strict non-empty subset" "rooted=$ROOTED whole=$WHOLE"
fi

# every caller in the rooted graph has a line range (the body-scan restriction must not drop one)
if jq -e '[.callees | keys[]] - [.methodLines | keys[]] | length == 0' "$OUT/rooted-cg.json" >/dev/null; then
    pass "every caller in the rooted graph has a methodLines entry"
else
    fail "the body-scan restriction dropped a method that is IN the graph" \
        "$(jq -c '[.callees | keys[]] - [.methodLines | keys[]]' "$OUT/rooted-cg.json")"
fi

# cfg-index accepts the seeded graph for ITS OWN root
$B cfg-index --call-graph "$OUT/rooted-cg.json" \
    --from "$ROOT_CLS" --from-method "$ROOT_METHOD" \
    --cfg-output "$OUT/rooted-idx.json" 2>/dev/null
assert_json_contains "$OUT/rooted-idx.json" \
    '.refIndex | length > 0' \
    "cfg-index accepts a seeded graph for its own root"

# ...and REFUSES a different root. Loudly -- not with an empty index.
if $B cfg-index --call-graph "$OUT/rooted-cg.json" \
        --from com.example.app.ExceptionService --from-method handleException \
        --cfg-output "$OUT/should-not-exist.json" >/dev/null 2>"$OUT/guard-err.txt"; then
    fail "cfg-index ACCEPTED a seeded graph for a root it was not seeded from" \
        "it must refuse loudly; a truncated index is indistinguishable from a correct one"
else
    if grep -q "root-seeded" "$OUT/guard-err.txt"; then
        pass "cfg-index refuses a seeded graph for a different root, and says why"
    else
        fail "cfg-index failed, but not with the seeded-graph error" "$(head -3 "$OUT/guard-err.txt")"
    fi
fi

# ...and whole-program cfg-index (no --from) REFUSES it too. Before this guard, whole-program
# mode indexed every method from bytecode but took call edges from the rooted graph -- a
# full-size, whole-program-shaped index with most call edges silently deleted.
if $B cfg-index --call-graph "$OUT/rooted-cg.json" \
        --cfg-output "$OUT/should-not-exist-2.json" >/dev/null 2>"$OUT/whole-guard-err.txt"; then
    fail "whole-program cfg-index ACCEPTED a root-seeded graph" \
        "there is no root that makes 'every method' a sound question against a rooted graph"
else
    if grep -q "root-seeded" "$OUT/whole-guard-err.txt"; then
        pass "whole-program cfg-index refuses a root-seeded graph, and says why"
    else
        fail "whole-program cfg-index failed, but not with the seeded-graph error" \
            "$(head -3 "$OUT/whole-guard-err.txt")"
    fi
fi

# calltree --from a root not in seededFrom: refused loudly.
if $UV calltree --callgraph "$OUT/rooted-cg.json" \
        --from-class com.example.app.ExceptionService --from-method handleException \
        >/dev/null 2>"$OUT/calltree-fwd-err.txt"; then
    fail "calltree forward ACCEPTED a seeded graph for a root it was not seeded from" \
        "a truncated forward tree is indistinguishable from a correct one"
else
    if grep -q "root-seeded" "$OUT/calltree-fwd-err.txt"; then
        pass "calltree forward refuses a seeded graph for a root it cannot answer, and says why"
    else
        fail "calltree forward failed, but not with the seeded-graph error" \
            "$(head -3 "$OUT/calltree-fwd-err.txt")"
    fi
fi

# calltree --to (backward) against ANY root-seeded graph: always refused, no approximation offered.
if $UV calltree --callgraph "$OUT/rooted-cg.json" \
        --to-class com.example.app.OrderService --to-method processOrder \
        >/dev/null 2>"$OUT/calltree-back-err.txt"; then
    fail "calltree backward ACCEPTED a root-seeded graph" \
        "backward queries need a whole-program graph; no approximation is sound"
else
    if grep -q "root-seeded" "$OUT/calltree-back-err.txt"; then
        pass "calltree backward refuses a root-seeded graph, and says why"
    else
        fail "calltree backward failed, but not with the seeded-graph error" \
            "$(head -3 "$OUT/calltree-back-err.txt")"
    fi
fi

# calltree accepts the seeded graph for a FORWARD query against its own seed root.
if $UV calltree --callgraph "$OUT/rooted-cg.json" \
        --from-class "$ROOT_CLS" --from-method "$ROOT_METHOD" \
        >"$OUT/calltree-own.json" 2>/dev/null; then
    assert_json_contains "$OUT/calltree-own.json" \
        '.nodes | length > 0' \
        "calltree forward accepts a seeded graph for its own seed root"
else
    fail "calltree forward REJECTED its own seed root" "this must be accepted"
fi

# jspmap: EL actions resolve to a Java entry point (CallSiteFixture.sameLineTwice) that is NOT
# in this graph's seededFrom -- refused, naming the offending entry point.
if $UV jspmap --jsp-dir "$FIXTURE/jsp" --beans "$FIXTURE/jsp/beans.json" \
        --call-graph "$OUT/rooted-cg.json" \
        >/dev/null 2>"$OUT/jspmap-err.txt"; then
    fail "jspmap ACCEPTED a seeded graph missing its EL-derived entry point" \
        "it must refuse, naming the entry point, not silently produce a truncated graph"
else
    if grep -q "root-seeded" "$OUT/jspmap-err.txt"; then
        pass "jspmap refuses a seeded graph missing its EL entry point, and says why"
    else
        fail "jspmap failed, but not with the seeded-graph error" "$(head -3 "$OUT/jspmap-err.txt")"
    fi
fi

# cfg-ui / cfg_lookup: inherently a whole-program browser -- refuses ANY root-seeded graph outright.
if UV_NO_SYNC=1 uv --directory "$REPO_ROOT/ui" run python -c \
        "from pathlib import Path; from cfg_lookup import load_callgraph_index; load_callgraph_index(Path('$OUT/rooted-cg.json'))" \
        >/dev/null 2>"$OUT/cfg-lookup-err.txt"; then
    fail "cfg_lookup.load_callgraph_index ACCEPTED a root-seeded graph" \
        "cfg-ui is a whole-program browser; every method outside the seed root's reach would" \
        "silently render with zero call candidates and zero drilldown links"
else
    if grep -q "root-seeded" "$OUT/cfg-lookup-err.txt"; then
        pass "cfg_lookup.load_callgraph_index refuses a root-seeded graph, and says why"
    else
        fail "cfg_lookup.load_callgraph_index failed, but not with the seeded-graph error" \
            "$(head -5 "$OUT/cfg-lookup-err.txt")"
    fi
fi

report
