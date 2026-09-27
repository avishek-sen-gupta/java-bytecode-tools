#!/usr/bin/env bash
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

METHOD="<com.example.app.OrderService: java.lang.String processOrder(int)>"

echo "ddg-slice stdin -> stdout pipeline"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null \
  | $B ddg-slice \
      --method "$METHOD" \
      --local-var "i0" 2>/dev/null \
  | tee "$OUT/ddg-slice.json" > /dev/null

assert_json_contains "$OUT/ddg-slice.json" \
  '.nodes | type == "array"' \
  "output has nodes array"

assert_json_contains "$OUT/ddg-slice.json" \
  '.edges | type == "array"' \
  "output has edges array"

assert_json_contains "$OUT/ddg-slice.json" \
  '.seed | has("method") and has("local_var")' \
  "seed has method and local_var fields"

assert_json_contains "$OUT/ddg-slice.json" \
  '[.edges[].edge_info.kind] | all(. != null)' \
  "all edges have edge_info.kind"

assert_json_contains "$OUT/ddg-slice.json" \
  '.seed.method == "'"$METHOD"'"' \
  "seed method is processOrder"

assert_json_contains "$OUT/ddg-slice.json" \
  '.seed.local_var == "i0"' \
  "seed local_var is i0"

echo ""
echo "ddg-slice --input/--output file mode"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/ddg-inter-cfg.json"

$B ddg-slice \
  --input "$OUT/ddg-inter-cfg.json" \
  --output "$OUT/ddg-slice-file.json" \
  --method "$METHOD" \
  --local-var "i0" 2>/dev/null

assert_json_contains "$OUT/ddg-slice-file.json" \
  '.nodes | type == "array"' \
  "file-mode output has nodes array"

echo ""
echo "ddg-slice missing local returns empty result"

$B ddg-slice \
  --input "$OUT/ddg-inter-cfg.json" \
  --output "$OUT/ddg-slice-empty.json" \
  --method "$METHOD" \
  --local-var "__nonexistent__" 2>/dev/null

assert_json_contains "$OUT/ddg-slice-empty.json" \
  '.nodes | length == 0' \
  "nonexistent local yields empty nodes"

assert_json_contains "$OUT/ddg-slice-empty.json" \
  '.edges | length == 0' \
  "nonexistent local yields empty edges"

echo ""
echo "a slice over a caller with two call sites carries no duplicate edges"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.BwTwoSites#twice \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/two-sites-slice-input.json"

$B ddg-slice \
  --input "$OUT/two-sites-slice-input.json" \
  --method "<com.example.app.BwTwoSites: java.lang.String twice(boolean)>" \
  --local-var '$stack4' \
  2>/dev/null > "$OUT/two-sites-slice.json"

# DdgSliceBuilder appends every incoming edge unconditionally, so a duplicate in the artifact
# becomes a duplicate here. This pins the fix at the consumer, where a user would see it.
# The edge count is asserted too: an empty slice would satisfy the duplicate check vacuously.
SLICE_DUPES=$(jq -r '(.edges | length) as $n | (.edges | unique | length) as $d
  | "\($n - $d) duplicate / \($n) checked"' "$OUT/two-sites-slice.json")
assert_json_contains "$OUT/two-sites-slice.json" \
  '(.edges | length) > 0' \
  "the slice reached something: $SLICE_DUPES"
assert_json_contains "$OUT/two-sites-slice.json" \
  '(.edges | length) == (.edges | unique | length)' \
  "slice edges are distinct: $SLICE_DUPES"

report
