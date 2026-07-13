#!/usr/bin/env bash
# Test: rooted cfg-index yields exactly the reachable subset of the whole-program index,
# and feeds cfg-root identically.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-index rooted mode"

ROOTED="$OUT/cfg-index-rooted.json"

# $B is defined by lib-test.sh as:
#     scripts/bytecode.sh --prefix com.example. $CP
# so it already carries the prefix and classpath.
#
# --call-graph is REQUIRED here: setup() builds the shared whole-program
# $OUT/cfg-index.json WITH --call-graph, and the callee provider determines which
# callees exist (call graph = CHA-resolved virtual dispatch; on-demand = declared
# invoke targets only). Both indexes must use the same provider or the equivalence
# assertion below fails for the wrong reason.
$B cfg-index \
    --call-graph "$OUT/callgraph.json" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    --cfg-output "$ROOTED" 2>/dev/null

assert_json_contains "$ROOTED" \
    '.refIndex | length > 0' \
    "rooted index has a non-empty refIndex"

assert_json_contains "$ROOTED" \
    'has("trace") | not' \
    "rooted index has no trace key (same schema as whole-program)"

assert_json_contains "$ROOTED" \
    '[.refIndex[].children[]? | select(.cycle == true)] | length == 0' \
    "rooted index never emits cycle"

# Strictly smaller than the whole-program index built by setup()
WHOLE_N=$(jq '.refIndex | length' "$OUT/cfg-index.json")
ROOTED_N=$(jq '.refIndex | length' "$ROOTED")
if [ "$ROOTED_N" -lt "$WHOLE_N" ]; then
    pass "rooted index ($ROOTED_N) is smaller than whole-program ($WHOLE_N)"
else
    fail "rooted index is not smaller" "rooted=$ROOTED_N whole=$WHOLE_N"
fi

# Every ref:true child must be a key in refIndex (the invariant cfg-root relies on)
assert_json_contains "$ROOTED" \
    '. as $d | [.refIndex[].children[]? | select(.ref == true) | .methodSignature]
       | all(. as $s | $d.refIndex | has($s))' \
    "every ref:true child is a key in refIndex"

# The rooted index must equal the reachable subset of the whole-program index
jq -S '.refIndex' "$ROOTED" > "$OUT/rooted-only.json"
jq -S --slurpfile r "$ROOTED" '
    .refIndex as $whole
    | ($r[0].refIndex | keys) as $keys
    | reduce $keys[] as $k ({}; . + {($k): $whole[$k]})
' "$OUT/cfg-index.json" > "$OUT/whole-subset.json"

if diff -q "$OUT/rooted-only.json" "$OUT/whole-subset.json" >/dev/null; then
    pass "rooted index equals the reachable subset of the whole-program index"
else
    fail "rooted index differs from the whole-program subset" \
         "$(diff "$OUT/rooted-only.json" "$OUT/whole-subset.json" | head -5)"
fi

# It must still feed cfg-root
$UV cfg-root \
    --input "$ROOTED" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    --output "$OUT/rooted-env.json" 2>/dev/null

assert_json_contains "$OUT/rooted-env.json" \
    '(has("trace") and has("refIndex"))' \
    "cfg-root consumes the rooted index unchanged"

report
