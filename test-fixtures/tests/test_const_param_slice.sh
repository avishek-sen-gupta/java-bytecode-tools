#!/usr/bin/env bash
# E2E test: a backward slice recovers the literal a sink's parameter was given, three
# call levels up. Without CONST_PARAM edges the slice stops at the topmost @parameter
# and the value is lost, because a constant argument has no reaching definition.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

SINK="<com.example.app.ConstArgFixture: java.lang.String sink(java.lang.String,int)>"
MIDDLE="<com.example.app.ConstArgFixture: java.lang.String middle(java.lang.String,int)>"

echo "constant-argument slice through ConstArgFixture.entry()"
echo "  entry(\"PGM0001\", 1300) -> middle(name, len) -> sink(name, len)"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.ConstArgFixture \
  --from-method entry \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null \
  | tee "$OUT/const-param-ddg.json" > /dev/null

# Both constants at the entry() call site become CONST_PARAM edges into middle().
assert_json_contains "$OUT/const-param-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM")] | length == 2' \
  "DDG has one CONST_PARAM edge per constant argument"

assert_json_contains "$OUT/const-param-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | sort == ["\"PGM0001\"", "1300"]' \
  "CONST_PARAM edges carry the literals as written at the call site"

# The string constant reaches @parameter0 of middle(), not @parameter1.
assert_json_contains "$OUT/const-param-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.value == "\"PGM0001\"") | .to] as $t
   | [.ddg.nodes[] | select(.id == $t[0]) | .stmt] | .[0] | test("@parameter0")' \
  "the string literal is matched to @parameter0 by argument position"

# Slice from the sink's parameter: two PARAM hops, then the literal.
cat "$OUT/const-param-ddg.json" \
  | $B ddg-slice --method "$SINK" --local-var "name" 2>/dev/null \
  | tee "$OUT/const-param-slice.json" > /dev/null

# Containment, not equality: the slice walker follows every incoming edge of each node it
# visits, whatever local that edge carries, so arriving at middle()'s call site brings len's
# constant along with name's. Over-approximate in the same way PARAM and HEAP edges already
# are; the consumer picks its parameter by looking at the edge's target.
assert_json_contains "$OUT/const-param-slice.json" \
  '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | index("\"PGM0001\"") != null' \
  "slice from sink.name reaches the literal three call levels up"

assert_json_contains "$OUT/const-param-slice.json" \
  '[.nodes[] | select(.local_var == "\"PGM0001\"") | .method] == ["<com.example.app.ConstArgFixture: java.lang.String entry()>"]' \
  "the constant is reported against the call site that wrote it"

assert_json_contains "$OUT/const-param-slice.json" \
  '[.nodes[] | select(.method == "'"$MIDDLE"'" and (.stmt | test("@parameter0")))] | length == 1' \
  "the slice passes through middle()'s parameter on the way"

report
