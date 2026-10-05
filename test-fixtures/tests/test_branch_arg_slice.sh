#!/usr/bin/env bash
# E2E test: an argument with one reaching definition per branch arm gets a PARAM edge from each,
# so a backward slice from the callee's parameter reaches every literal the argument may carry.
# With one PARAM edge per argument the slice silently reports a single arm's value.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

ENTRY="<com.example.app.BranchArgFixture: java.lang.String entry(boolean)>"
SINK="<com.example.app.BranchArgFixture: java.lang.String sink(java.lang.String)>"

echo "branch-dependent argument: code is \"PGM_X\" or, when overridden, \"PGM_Y\""

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.BranchArgFixture#entry \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null \
  | tee "$OUT/branch-arg-ddg.json" \
  | $B ddg-slice --method "$SINK" --local-var code 2>/dev/null \
  > "$OUT/branch-arg-slice.json"

assert_json_contains "$OUT/branch-arg-ddg.json" \
  '(.ddg.nodes | INDEX(.id)) as $node
   | [.ddg.edges[] | select(.edge_info.kind == "PARAM" and (.to | startswith("'"$SINK"'")))
      | $node[.from].stmt] | sort == ["code = \"PGM_X\"", "code = \"PGM_Y\""]' \
  "the argument gets one PARAM edge from each reaching definition"

assert_json_contains "$OUT/branch-arg-slice.json" \
  '[.nodes[] | select(.method == "'"$ENTRY"'") | .stmt] | sort == ["code = \"PGM_X\"", "code = \"PGM_Y\""]' \
  "the slice reaches both branch arms' literals"

assert_json_contains "$OUT/branch-arg-slice.json" \
  '[.nodes[] | select(.constant) | .constant] | sort_by(.value)
   == [{"kind": "string_constant", "value": "PGM_X"}, {"kind": "string_constant", "value": "PGM_Y"}]' \
  "each arm's literal is carried as the node's constant"

report
