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
    'has("trace")' \
    "rooted index is the {trace, refIndex} envelope"

assert_json_contains "$ROOTED" \
    '.refIndex | has("<com.example.app.OrderController: java.lang.String handleGet(int)>") | not' \
    "root is excluded from refIndex (it lives in trace)"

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

# The rooted index's refIndex must equal the reachable subset of the whole-program index
# (the root itself is excluded from refIndex -- it lives in trace instead -- so the key set
# used to slice the whole-program index comes from the ROOTED refIndex, which already
# excludes it).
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

# The rooted trace must match the root method's CFG from the whole-program index (plus
# fromClass/fromLine grafted on).
jq -S '.refIndex["<com.example.app.OrderController: java.lang.String handleGet(int)>"]
    + {fromClass: "com.example.app.OrderController", fromLine: 0}' \
    "$OUT/cfg-index.json" > "$OUT/whole-root-cfg.json"
jq -S '.trace' "$ROOTED" > "$OUT/rooted-trace.json"

if diff -q "$OUT/whole-root-cfg.json" "$OUT/rooted-trace.json" >/dev/null; then
    pass "rooted trace equals the whole-program root CFG (+ fromClass/fromLine)"
else
    fail "rooted trace differs from the whole-program root CFG" \
         "$(diff "$OUT/whole-root-cfg.json" "$OUT/rooted-trace.json" | head -5)"
fi

# cfg-root must still work downstream, fed from the (still-flat) whole-program index -- the
# rooted cfg-index output is now itself the envelope, so it is no longer a valid --input for
# the Python cfg-root promoter (see run_cfg_root in lib-test.sh).
run_cfg_root "$OUT/rooted-env.json" \
    --from com.example.app.OrderController \
    --from-method handleGet 2>/dev/null

assert_json_contains "$OUT/rooted-env.json" \
    '(has("trace") and has("refIndex"))' \
    "cfg-root still produces the envelope from the whole-program index"

report
