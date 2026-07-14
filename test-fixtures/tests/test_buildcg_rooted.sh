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

report
