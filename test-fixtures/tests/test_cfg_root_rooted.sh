#!/usr/bin/env bash
# Test: rooted cfg-root emits the {trace, refIndex} envelope directly.
#
# Whole-program mode was removed (Task 2): cfg-root always requires --from, and there is no
# longer a whole-program index to compare a rooted result against. This test previously verified
# equivalence between a rooted subset and a shared whole-program index built by setup(); that
# comparison is gone because the whole-program artifact it depended on no longer exists.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-root rooted mode"

ROOTED="$OUT/cfg-root-rooted.json"

run_cfg_root "$ROOTED" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    2>/dev/null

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

assert_json_field "$ROOTED" \
    '.trace.fromClass' \
    'com.example.app.OrderController' \
    "trace records fromClass"

assert_json_field "$ROOTED" \
    '.trace.methodSignature' \
    '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
    "trace is the root method's own CFG"

# Every ref:true child must be a key in refIndex (the invariant downstream tooling relies on)
assert_json_contains "$ROOTED" \
    '. as $d | [.refIndex[].children[]? | select(.ref == true) | .methodSignature]
       | all(. as $s | $d.refIndex | has($s))' \
    "every ref:true child is a key in refIndex"

report
