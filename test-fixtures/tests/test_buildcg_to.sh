#!/usr/bin/env bash
# Test: buildcg-to searches backward to a target, and the artifact is self-describing.
#
# A backward-sliced callgraph.json has the SAME schema as a whole-program one but carries PATH
# EDGES ONLY. Fed a forward query it would return well-formed, plausible, SILENTLY TRUNCATED
# output. It must fail LOUDLY instead, and this test asserts the failure -- on the message naming
# the graph as backward-sliced, not merely on a non-zero exit code.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

# This script must not depend on another test having run first: `setup` already builds
# $OUT/callgraph.json in sequential mode, and copies it from SHARED_OUT in parallel mode, but
# guard it explicitly so this script also passes if invoked completely standalone.
if [ ! -f "$OUT/callgraph.json" ]; then
    $B buildcg --output "$OUT/callgraph.json"
fi

echo "buildcg-to: backward slice"

TARGET='<com.example.app.BwSink: java.lang.String record(java.lang.String)>'

$B buildcg-to --to "$TARGET" --output "$OUT/backward-cg.json"

assert_json_contains "$OUT/backward-cg.json" \
    '.seededTo | length == 1' \
    "backward buildcg-to records its target in seededTo"

assert_json_contains "$OUT/backward-cg.json" \
    'has("seededFrom") | not' \
    "a backward slice carries no seededFrom"

assert_json_contains "$OUT/callgraph.json" \
    'has("seededTo") | not' \
    "whole-program buildcg has NO seededTo (absent = not a backward slice)"

BACK=$(jq '.callees | length' "$OUT/backward-cg.json")
WHOLE=$(jq '.callees | length' "$OUT/callgraph.json")
if [ "$BACK" -lt "$WHOLE" ] && [ "$BACK" -gt 0 ]; then
    pass "backward slice is a strict, non-empty subset ($BACK of $WHOLE callers)"
else
    fail "backward slice is not a strict non-empty subset" "backward=$BACK whole=$WHOLE"
fi

# every caller in the slice has a line range
if jq -e '[.callees | keys[]] - [.methodLines | keys[]] | length == 0' "$OUT/backward-cg.json" >/dev/null; then
    pass "every caller in the backward slice has a methodLines entry"
else
    fail "the body-scan restriction dropped a method that is IN the slice" \
        "$(jq -c '[.callees | keys[]] - [.methodLines | keys[]]' "$OUT/backward-cg.json")"
fi

# the slice equals the whole-program ancestors of the target -- the E2E half of the gate.
# Two empty strings compare equal, so each side is separately checked non-empty before the
# comparison is trusted -- a check that verified nothing must not be able to report success.
ANCESTORS=$(jq -r --arg t "$TARGET" '
    [ .callees | to_entries[] | select(.value | index($t)) | .key ] | sort | .[]
  ' "$OUT/callgraph.json")
SLICE_DIRECT=$(jq -r --arg t "$TARGET" '
    [ .callees | to_entries[] | select(.value | index($t)) | .key ] | sort | .[]
  ' "$OUT/backward-cg.json")
ANCESTORS_COUNT=$(printf '%s\n' "$ANCESTORS" | grep -c . || true)
SLICE_COUNT=$(printf '%s\n' "$SLICE_DIRECT" | grep -c . || true)
if [ -n "$ANCESTORS" ] && [ -n "$SLICE_DIRECT" ] && [ "$ANCESTORS" = "$SLICE_DIRECT" ]; then
    pass "direct callers of the target match whole-program ($ANCESTORS_COUNT compared)"
else
    fail "direct callers diverge from whole-program" \
        "whole=$ANCESTORS_COUNT compared, slice=$SLICE_COUNT compared -- [$ANCESTORS] vs [$SLICE_DIRECT]"
fi

# a forward query on a backward slice must be REFUSED, with a message naming the graph as
# backward-sliced -- not merely a non-zero exit, which could as easily be an unrelated failure.
if $UV calltree --callgraph "$OUT/backward-cg.json" \
        --from-class com.example.app.BwSink --from-method record \
        >/dev/null 2>"$OUT/calltree-fwd-err.txt"; then
    fail "calltree accepted a forward query on a backward-sliced graph" "it must refuse"
else
    if grep -q "backward-sliced" "$OUT/calltree-fwd-err.txt"; then
        pass "calltree refuses a forward query on a backward-sliced graph, and says why"
    else
        fail "calltree refused the forward query, but not with the backward-sliced message" \
            "$(head -5 "$OUT/calltree-fwd-err.txt")"
    fi
fi

# a backward query on the SAME backward slice must be ACCEPTED -- that is the whole point of the
# completeness property: any method present in the slice answers a backward query soundly.
if $UV calltree --callgraph "$OUT/backward-cg.json" \
        --to-class com.example.app.BwSink --to-method record \
        >"$OUT/calltree-back.json" 2>/dev/null; then
    assert_json_contains "$OUT/calltree-back.json" \
        '.nodes | length > 0' \
        "calltree backward accepts a backward-sliced graph for its own target"
else
    fail "calltree backward REJECTED a backward-sliced graph for its own target" \
        "this must be accepted -- it is the completeness property this tool exists for"
fi

report
