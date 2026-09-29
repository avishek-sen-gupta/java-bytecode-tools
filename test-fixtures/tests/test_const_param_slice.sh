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
  --from com.example.app.ConstArgFixture#entry \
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

# Equality, not containment. The walk stops at the call site that wrote the literal, so len's
# 1300 no longer arrives alongside name's constant. This assertion was containment, with a comment
# arguing the conflation was acceptable over-approximation -- it was asserting the bug.
#
# 1300 does still appear in that call site's `stmt` text, which names every argument. That is not
# fixable by traversal: the per-parameter answer is the CONST_PARAM edge value, matched by argument
# index, and a consumer must read the edge rather than scrape the text.
assert_json_contains "$OUT/const-param-slice.json" \
  '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | unique == ["\"PGM0001\""]' \
  "slice from sink.name reports only name's literal, three call levels up"

assert_json_contains "$OUT/const-param-slice.json" \
  '[.nodes[] | select(.local_var == "\"PGM0001\"") | .method] == ["<com.example.app.ConstArgFixture: java.lang.String entry()>"]' \
  "the constant is reported against the call site that wrote it"

assert_json_contains "$OUT/const-param-slice.json" \
  '[.nodes[] | select(.method == "'"$MIDDLE"'" and (.stmt | test("@parameter0")))] | length == 1' \
  "the slice passes through middle()'s parameter on the way"

echo ""
echo "a literal containing a comma survives argument matching"

# The argument list is read off the AST-derived invoke operands. When it was recovered by splitting
# the rendered statement on commas, this fixture produced ONE edge carrying "PGM and silently lost
# 1300's edge -- actively wrong and lossy in the same breath.
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.CommaArgFixture#entry \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/comma-ddg.json"

COMMA_VALUES=$(jq -r '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value]
  | sort | join(" ")' "$OUT/comma-ddg.json")
COMMA_EDGES=$(jq '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM")] | length' "$OUT/comma-ddg.json")

assert_json_contains "$OUT/comma-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | sort
   == ["\"PGM,001\"", "1300"]' \
  "both literals arrive intact [$COMMA_VALUES] / $COMMA_EDGES CONST_PARAM edges"

# Matched by argument index, not by position in a split string.
assert_json_contains "$OUT/comma-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.value == "\"PGM,001\"") | .to] as $t
   | [.ddg.nodes[] | select(.id == $t[0]) | .stmt] | .[0] | test("@parameter0")' \
  "the comma-bearing literal still lands on @parameter0"

report
