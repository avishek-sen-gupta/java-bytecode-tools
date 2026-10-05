#!/usr/bin/env bash
# E2E test: for each way a literal can reach a sink's parameter, the backward slice ends at the
# statement that wrote the literal down and reports its value as data -- a node's `constant` for a
# literal written into a return, field or local, a CONST_PARAM edge's `value` for a literal passed
# as an argument. Nothing has to be recovered by parsing `stmt`.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

SINK="<com.example.app.ConstTerminalFixture: java.lang.String sink(java.lang.String)>"

# Every literal value the slice reports, by where it reports it.
TERMINALS='{
  constants: [.nodes[] | select(.constant) | .constant.value] | sort,
  const_params: [.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | sort
}'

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

assert_terminals() {
  local entry="$1" expected="$2" label="$3"
  local out="$OUT/const-terminal-$entry.json"
  slice_from "$entry" "$out"
  local actual
  actual=$(jq -c "$TERMINALS" "$out")
  assert_json_contains "$out" "$TERMINALS == $expected" "$label [$actual]"
}

echo "constant terminals: where each literal reaching ConstTerminalFixture.sink is reported"

# javac copies a compile-time constant into its use site, so no field is read at all.
assert_terminals inlinedConstant \
  '{"constants": [], "const_params": ["\"PGM_A\""]}' \
  "static final constant handed straight to the sink: a CONST_PARAM edge"

assert_terminals inlinedConstantViaGetter \
  '{"constants": ["PGM_A"], "const_params": []}' \
  "static final constant returned by a getter: the return's constant"

assert_terminals instanceField \
  '{"constants": ["PGM0042"], "const_params": []}' \
  "instance field defaulted to a literal: the initializer's constant"

# HEAP edges are unordered, so the initializer the setter overwrote is still reported. Both are
# possible values, not one answer; pinned so a change to that over-approximation is noticed.
assert_terminals instanceFieldOverwrittenBySetter \
  '{"constants": ["PGM0042"], "const_params": ["\"PGM9999\""]}' \
  "instance field overwritten by a setter: initializer and setter argument both reported"

assert_terminals staticField \
  '{"constants": ["PGM_C"], "const_params": []}' \
  "non-final static field: <clinit>'s constant"

assert_terminals staticFieldFromOwnCall \
  '{"constants": ["PGM_D"], "const_params": []}' \
  "static field initialised by analysed code: the called method's returned constant"

# The JDK is outside the calltree; the value is not a literal this tool can see.
assert_terminals staticFieldFromJdkCall \
  '{"constants": [], "const_params": []}' \
  "static field initialised by a JDK call: no literal reported"

echo ""
echo "known gap: a field's implicit default value is never reported"

assert_terminals unsetInstanceField \
  '{"constants": [], "const_params": []}' \
  "a never-written field reports no value"

assert_json_contains "$OUT/const-terminal-unsetInstanceField.json" \
  '[.edges[].to | "\(.method)#\(.stmt_id)"] as $into
   | [.nodes[] | select(("\(.method)#\(.stmt_id)") as $id | $into | index($id) | not) | .stmt]
   == ["$stack1 = this.<com.example.app.ConstTerminalUnsetDto: java.lang.String code>"]' \
  "the slice dead-ends at the field read (see docs/tools/ddg-slice.md, Known limitations)"

report
