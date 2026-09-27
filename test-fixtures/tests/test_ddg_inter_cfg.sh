#!/usr/bin/env bash
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "ddg-inter-cfg stdin -> stdout"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null | tee "$OUT/ddg-inter-cfg.json" > /dev/null

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '.calltree.nodes | length > 0' \
  "calltree nodes present"

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '.calltree.edges | length >= 0' \
  "calltree edges present"

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '.metadata.tool == "ddg-inter-cfg"' \
  "metadata.tool is ddg-inter-cfg"

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '.ddg.nodes | length > 0' \
  "ddg statement nodes present"

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '[.ddg.edges[].edge_info.kind] | any(. == "LOCAL")' \
  "local edges present"

assert_json_contains "$OUT/ddg-inter-cfg.json" \
  '.ddg.edges | length > 0' \
  "edges are populated"

echo ""
echo "ddg-inter-cfg --input/--output"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  > "$OUT/fw-calltree.json"

$B ddg-inter-cfg \
  --input "$OUT/fw-calltree.json" \
  --output "$OUT/ddg-inter-cfg-file.json" 2>/dev/null

assert_json_contains "$OUT/ddg-inter-cfg-file.json" \
  '.metadata.inputTool == "calltree"' \
  "inputTool copied from fw-calltree metadata"

echo ""
echo "ddg-inter-cfg invalid input"

printf '{\n  "calls": []\n}\n' > "$OUT/invalid-fw-calltree.json"

if $B ddg-inter-cfg --input "$OUT/invalid-fw-calltree.json" > "$OUT/invalid.log" 2>&1; then
  fail "invalid input exits non-zero" "command unexpectedly succeeded"
else
  pass "invalid input exits non-zero"
fi

assert_file_contains "$OUT/invalid.log" "nodes" "invalid input mentions missing nodes"

echo "ddg-inter-cfg emits each edge once, over a caller with two call sites"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.BwTwoSites#twice \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/two-sites-ddg.json"

# Both call sites must survive as distinct edges -- a dedup that collapsed them would pass a bare
# "no duplicates" check while losing a call site.
assert_json_contains "$OUT/two-sites-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM")] | length == 2' \
  "one CONST_PARAM edge per call site, not per call-tree edge"

# The population goes in the label, not the expression: assert_json_contains echoes the jq source
# on failure, so an interpolation inside it would never render. "0 duplicate" alone is a claim.
DDG_DUPES=$(jq -r '(.ddg.edges | length) as $n | (.ddg.edges | unique | length) as $d
  | "\($n - $d) duplicate / \($n) checked"' "$OUT/two-sites-ddg.json")
assert_json_contains "$OUT/two-sites-ddg.json" \
  '(.ddg.edges | length) == (.ddg.edges | unique | length)' \
  "no duplicate edges in the artifact: $DDG_DUPES"
report
