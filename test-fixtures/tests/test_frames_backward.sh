#!/usr/bin/env bash
# Test: calltree --to returns flat {nodes, calls, metadata} backward trace.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "calltree --to (backward trace)"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --to com.example.app.JdbcOrderRepository#findById \
  2>/dev/null | tee "$OUT/backward-chains.json" > /dev/null

assert_json_contains "$OUT/backward-chains.json" \
    '.nodes | length > 0' \
    "nodes present"

assert_json_contains "$OUT/backward-chains.json" \
    '.calls | length > 0' \
    "calls present"

assert_json_contains "$OUT/backward-chains.json" \
    '.metadata.tool == "calltree"' \
    "metadata.tool is calltree"

assert_json_contains "$OUT/backward-chains.json" \
    '.metadata.toClass == "com.example.app.JdbcOrderRepository"' \
    "metadata.toClass correct"

assert_json_contains "$OUT/backward-chains.json" \
    '[.nodes | to_entries[].value.class] | any(. == "com.example.app.JdbcOrderRepository")' \
    "target class in nodes"

echo ""
echo "calltree --to C:line names the same method as C#m"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --to "com.example.app.JdbcOrderRepository:$FIND_BY_ID_LINE" \
  2>/dev/null | tee "$OUT/backward-by-line.json" > /dev/null

assert_json_contains "$OUT/backward-by-line.json" \
    '.metadata.toClass == "com.example.app.JdbcOrderRepository" and .metadata.toMethod == "findById"' \
    "line form resolves to findById"

if [ "$(jq -S '.nodes | keys' "$OUT/backward-by-line.json")" = "$(jq -S '.nodes | keys' "$OUT/backward-chains.json")" ] \
    && [ "$(jq '.nodes | length' "$OUT/backward-by-line.json")" -gt 0 ]; then
    pass "line form and C#m form reach the same $(jq '.nodes | length' "$OUT/backward-by-line.json") nodes"
else
    fail "line form and C#m form reach different nodes" "compare backward-by-line.json with backward-chains.json"
fi

echo ""
echo "rev-calltree bridge deduplication (covariant return type)"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --to com.example.app.CovConcreteDao#lookup \
  2>/dev/null | tee "$OUT/backward-cov.json" > /dev/null

assert_json_contains "$OUT/backward-cov.json" \
    '.nodes | length > 0' \
    "bridge dedup: nodes present"

report
