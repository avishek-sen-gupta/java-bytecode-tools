#!/usr/bin/env bash
# E2E: slicing a passthrough argument must not report constants belonging to an unrelated
# receiver's construction chain. Two shapes, two distinct causes:
#   - the delegate chain leaks via a CONST_PARAM edge whose call site used to be expanded
#   - the field-read chain leaks via the read's receiver, which no constant handling touches
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "receiver-conflation slice"

DAO="<com.example.app.Remote: java.lang.String dao(java.lang.String,java.lang.String)>"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.ReceiverConflationFixture#load \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/rc-ddg.json"

# Control: both constants ARE in the DDG, so the slice has something to get wrong.
assert_json_contains "$OUT/rc-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | sort
   == ["\"PGM001\"", "\"ejb/example/service/RemoteHome\""]' \
  "the DDG carries both constants"

$B ddg-slice --input "$OUT/rc-ddg.json" --method "$DAO" --local-var "pgm" \
  2>/dev/null > "$OUT/rc-slice.json"

RC_NODES=$(jq '.nodes | length' "$OUT/rc-slice.json")
RC_CONSTS=$(jq -r '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value]
  | unique | join(", ")' "$OUT/rc-slice.json")

# Asserting on CONST_PARAM edge values ALONE is blind to this bug: the receiver's constant arrives
# in a node's `stmt` text, not as an edge value, so that assertion passes on the broken build. What
# the reporting consumer does is extract string literals from the whole slice -- so assert on that.
RC_LITERALS=$(jq -r '[.nodes[].stmt, (.edges[].edge_info.value // empty)] | map(. // "") | join(" ")' \
  "$OUT/rc-slice.json" | grep -oE '"[^"]+"' | grep -v makeConcatWithConstants | sort -u | tr '\n' ' ')
if [ "$RC_LITERALS" = '"PGM001" ' ]; then
    pass "every string literal in the slice is name's own [$RC_LITERALS] / $RC_NODES nodes checked"
else
    fail "the slice carries a literal that is not the traced argument's" \
        "got [$RC_LITERALS] over $RC_NODES nodes, expected only \"PGM001\""
fi

assert_json_contains "$OUT/rc-slice.json" \
  '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | unique
   == ["\"PGM001\""]' \
  "the CONST_PARAM edge carries only name's literal [$RC_CONSTS] / $RC_NODES nodes"

assert_json_contains "$OUT/rc-slice.json" \
  '[.nodes[] | select(.method | test("ServiceLocator"))] | length == 0' \
  "no ServiceLocator node in the slice / $RC_NODES nodes checked"

echo ""
echo "heap-receiver slice"

SINK="<com.example.app.HeapReceiverFixture: java.lang.String sink(java.lang.String)>"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.HeapReceiverFixture#run \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg --unbounded 2>/dev/null > "$OUT/hr-ddg.json"

# HEAP edges are opt-in behind --unbounded; without one this case would prove nothing.
assert_json_contains "$OUT/hr-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "HEAP")] | length == 1' \
  "the field write/read pair produced a HEAP edge"

$B ddg-slice --input "$OUT/hr-ddg.json" --method "$SINK" --local-var "pgm" \
  2>/dev/null > "$OUT/hr-slice.json"

HR_NODES=$(jq '.nodes | length' "$OUT/hr-slice.json")

assert_json_contains "$OUT/hr-slice.json" \
  '[.nodes[] | select(.stmt | test("jndi/unrelated/HolderHome"))] | length == 0' \
  "the receiver's JNDI constant is absent / $HR_NODES nodes checked"

assert_json_contains "$OUT/hr-slice.json" \
  '[.edges[].edge_info.kind] | contains(["HEAP"])' \
  "the slice still crosses the HEAP edge to the write / $HR_NODES nodes"

report
