#!/usr/bin/env bash
# Test: xtrace emits stmt IDs in the CFG and matching entries in the stmt-AST sidecar.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

echo "xtrace stmt AST sidecar"

run_xtrace "$OUT/sidecar-trace.json" "$OUT/sidecar-stmt-ast.json" \
  --call-graph "$OUT/callgraph.json" \
  --from com.example.app.OrderService --from-method processOrder 2>/dev/null

assert_json_contains "$OUT/sidecar-trace.json" \
    '.trace.blocks[].stmts[] | has("stmtId")' \
    "cfg stmts include stmtId"

assert_json_contains "$OUT/sidecar-stmt-ast.json" \
    'to_entries | length > 0' \
    "stmt sidecar has entries"

assert_json_contains "$OUT/sidecar-stmt-ast.json" \
    '.[] | has("stmtKind") and has("jimple") and has("ast") and has("sourceNames")' \
    "sidecar entries have wrapper fields"

assert_json_contains "$OUT/sidecar-stmt-ast.json" \
    '.[] | select(.stmtKind == "JIfStmt" and .sourceNames.order? == "order") | .ast.condition.symbol == " != "' \
    "if stmt preserves direct Jackson condition structure"

assert_json_contains "$OUT/sidecar-stmt-ast.json" \
    '.[] | select(.stmtKind == "JAssignStmt" and (.ast.rightOp.fieldSignature.name? == "repo")) | .ast.rightOp.base.name == "this"' \
    "field dereference stmt preserves direct Jackson field structure"

if jq -e --slurpfile sidecar "$OUT/sidecar-stmt-ast.json" \
      '[.trace.blocks[].stmts[].stmtId | select($sidecar[0][.] != null)] | length > 0' \
      "$OUT/sidecar-trace.json" >/dev/null 2>&1; then
    pass "cfg stmtIds join against sidecar keys"
else
    fail "cfg stmtIds join against sidecar keys" "jq join expression returned false"
fi

report
