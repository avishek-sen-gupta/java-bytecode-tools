#!/usr/bin/env bash
# E2E test: with --unbounded, a backward slice follows a static field read into the <clinit>
# write that gave the field its value. Without static HEAP edges every one of these slices ends
# at the field read itself.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

SINK="<com.example.app.ConstTerminalFixture: java.lang.String sink(java.lang.String)>"
CONSTS="com.example.app.ConstTerminalConsts"

# Statements of the slice's leaves: nodes no slice edge flows into, i.e. where the walk stopped.
LEAVES='[.edges[].to | "\(.method)#\(.stmt_id)"] as $into
  | [.nodes[] | select(("\(.method)#\(.stmt_id)") as $id | $into | index($id) | not) | .stmt]
  | sort'

slice_from() {
  local entry="$1" out="$2"
  $UV calltree \
    --callgraph "$OUT/callgraph.json" \
    --from "com.example.app.ConstTerminalFixture#$entry" \
    --pattern 'com\.example' \
    | $B ddg-inter-cfg --unbounded 2>/dev/null \
    | $B ddg-slice --method "$SINK" --local-var code 2>/dev/null \
    > "$out"
}

echo "static field slice: a non-final static field initialised to a literal"
slice_from staticField "$OUT/static-field-slice.json"

assert_json_contains "$OUT/static-field-slice.json" \
  '[.edges[] | select(.edge_info.kind == "HEAP") | .edge_info.field]
   == ["<'"$CONSTS"': java.lang.String mutableCode>"]' \
  "the read is linked to the field's write by one HEAP edge"

assert_json_contains "$OUT/static-field-slice.json" \
  "$LEAVES == [\"<$CONSTS: java.lang.String mutableCode> = \\\"PGM_C\\\"\"]" \
  "the slice ends at <clinit>'s write of the literal"

echo ""
echo "static field slice: initialised by a JDK call"
slice_from staticFieldFromJdkCall "$OUT/static-field-jdk-slice.json"

# The JDK is outside the calltree, so the walk stops at the call: the value is not a literal this
# tool can see, and nothing must pretend otherwise.
assert_json_contains "$OUT/static-field-jdk-slice.json" \
  "$LEAVES | length == 1 and (.[0] | test(\"= staticinvoke <java.lang.String: java.lang.String valueOf\"))" \
  "the slice ends at the String.valueOf call in <clinit>"

echo ""
echo "static field slice: initialised by a call into analysed code"
slice_from staticFieldFromOwnCall "$OUT/static-field-own-slice.json"

assert_json_contains "$OUT/static-field-own-slice.json" \
  "$LEAVES == [\"return \\\"PGM_D\\\"\"]" \
  "the slice follows <clinit>'s call into the code source and ends at its returned literal"

report
