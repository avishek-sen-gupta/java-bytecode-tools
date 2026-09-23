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

$B buildcg --from "$ROOT_CLS"#"$ROOT_METHOD" --output "$OUT/rooted-cg.json"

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

# cfg-root accepts the seeded graph for ITS OWN root
$B cfg-root --call-graph "$OUT/rooted-cg.json" \
    --from "$ROOT_CLS"#"$ROOT_METHOD" \
    --cfg-output "$OUT/rooted-idx.json" 2>/dev/null
assert_json_contains "$OUT/rooted-idx.json" \
    '.refIndex | length > 0' \
    "cfg-root accepts a seeded graph for its own root"

# ...and REFUSES a different root. Loudly -- not with an empty index.
if $B cfg-root --call-graph "$OUT/rooted-cg.json" \
        --from com.example.app.ExceptionService#handleException \
        --cfg-output "$OUT/should-not-exist.json" >/dev/null 2>"$OUT/guard-err.txt"; then
    fail "cfg-root ACCEPTED a seeded graph for a root it was not seeded from" \
        "it must refuse loudly; a truncated index is indistinguishable from a correct one"
else
    if grep -q "root-seeded" "$OUT/guard-err.txt"; then
        pass "cfg-root refuses a seeded graph for a different root, and says why"
    else
        fail "cfg-root failed, but not with the seeded-graph error" "$(head -3 "$OUT/guard-err.txt")"
    fi
fi

# --from is now mandatory (whole-program mode was removed): cfg-root without --from is refused
# unconditionally, for ANY call graph -- there is no longer a "whole-program cfg-root accepts a
# root-seeded graph" question to ask, because there is no whole-program cfg-root anymore.
if $B cfg-root --call-graph "$OUT/rooted-cg.json" \
        --cfg-output "$OUT/should-not-exist-2.json" >/dev/null 2>"$OUT/whole-guard-err.txt"; then
    fail "cfg-root ACCEPTED a call with no --from" \
        "--from is mandatory; whole-program mode was removed"
else
    if grep -q -- "--from" "$OUT/whole-guard-err.txt"; then
        pass "cfg-root without --from is refused, and says why"
    else
        fail "cfg-root without --from failed, but not with the missing --from error" \
            "$(head -3 "$OUT/whole-guard-err.txt")"
    fi
fi

# calltree --from a root not in seededFrom: refused loudly.
if $UV calltree --callgraph "$OUT/rooted-cg.json" \
        --from com.example.app.ExceptionService#handleException \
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

# calltree --to (backward) against a root-seeded graph: answered within the seeds' reach, the
# scope recorded in metadata and announced on stderr. JdbcOrderRepository.findById has two callers,
# processOrder and orderExists; only processOrder is reachable from the seed root.
FIND_BY_ID=com.example.app.JdbcOrderRepository#findById
if $UV calltree --callgraph "$OUT/rooted-cg.json" --to "$FIND_BY_ID" \
        >"$OUT/calltree-back.json" 2>"$OUT/calltree-back-err.txt"; then
    assert_json_contains "$OUT/calltree-back.json" \
        '[.nodes | keys[] | select(test("OrderService: .* processOrder\\("))] | length == 1' \
        "calltree backward on a root-seeded graph finds the caller the seed root reaches"
    assert_json_contains "$OUT/calltree-back.json" \
        '[.nodes | keys[] | select(test("orderExists"))] | length == 0' \
        "calltree backward on a root-seeded graph omits the caller the seed root does not reach"
    assert_json_contains "$OUT/calltree-back.json" \
        '.metadata.seededFrom[0] | contains("processOrder")' \
        "calltree backward on a root-seeded graph records seededFrom in its metadata"
    if grep -q "root-seeded" "$OUT/calltree-back-err.txt"; then
        pass "calltree backward on a root-seeded graph announces its scope on stderr"
    else
        fail "calltree backward on a root-seeded graph said nothing about its scope" \
            "$(head -3 "$OUT/calltree-back-err.txt")"
    fi
else
    fail "calltree backward REFUSED a root-seeded graph" "$(head -3 "$OUT/calltree-back-err.txt")"
fi

# Control: on the whole-program graph the same query finds BOTH callers, so the omission above
# is the seeded scope, not a lost edge.
$UV calltree --callgraph "$OUT/callgraph.json" --to "$FIND_BY_ID" >"$OUT/calltree-back-whole.json"
assert_json_contains "$OUT/calltree-back-whole.json" \
    '[.nodes | keys[] | select(test("orderExists|processOrder\\("))] | length == 2' \
    "calltree backward on the whole-program graph finds both callers of findById"

# calltree accepts the seeded graph for a FORWARD query against its own seed root.
if $UV calltree --callgraph "$OUT/rooted-cg.json" \
        --from "$ROOT_CLS#$ROOT_METHOD" \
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
