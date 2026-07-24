#!/usr/bin/env bash
# Test: reaching-conditions (Python) enumerates per-path conditions via the cfg-root pipeline.
# Pipeline: cfg-root (+ --ir-output sidecar) → xtrace-slice (intra) → reaching-conditions --ir
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "reaching-conditions (Python)"

FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

# Extract line numbers from fixture dump
BRANCH_START=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineStart' "$OUT/dump-fixture.json")
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-fixture.json")
FIELD_START=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineStart' "$OUT/dump-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-fixture.json")
# ternaryFieldAccess's invoke sits on its own line (lineEnd); the branch that defines the $stack
# field base sits on earlier lines (lineStart..lineEnd-1). Slicing to lineEnd only keeps the
# invoke block — see the cross-slice section below.
TERNARY_INVOKE_LINE=$(jq -r '.methods[] | select(.method == "ternaryFieldAccess") | .lineEnd' "$OUT/dump-fixture.json")

# ── diamond CFG (branchThenSink) ────────────────────────────────────────────

run_cfg_root "$OUT/rc-branch-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-method branchThenSink \
  --ir-output "$OUT/rc-branch-ir.json" \
  2>/dev/null

$UV xtrace-slice --expand-refs \
  --input "$OUT/rc-branch-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-line "$BRANCH_START" \
  --to "$FIXTURE_CLASS" \
  --to-line "$BRANCH_SINK" \
  --output "$OUT/rc-branch-sliced.json"

$UV reaching-conditions \
  --cfg "$OUT/rc-branch-sliced.json" \
  --ir "$OUT/rc-branch-ir.json" \
  --output "$OUT/rc-branch.json"

assert_json_field "$OUT/rc-branch.json" 'length' '2' \
  "branchThenSink produces two paths"

# Both paths share the same branch condition (Jimple negates x > 0 to x <= 0 for the if-goto)
assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .jimple] | all(. == "x <= 0")' \
  "explicit condition jimple is 'x <= 0'"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .source] | all(. == "x")' \
  "explicit condition source is 'x'"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .class] | all(. == "com.example.app.ReachingConditionsFixture")' \
  "explicit condition class is ReachingConditionsFixture"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .line] | all(. == 20)' \
  "explicit condition is at line 20"

# The two paths take opposite branches
assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .polarity] | (contains(["true"]) and contains(["false"]))' \
  "two paths have opposite polarities"

# ── linear CFG with field dereference (fieldAccess) ─────────────────────────

run_cfg_root "$OUT/rc-field-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-method fieldAccess \
  --ir-output "$OUT/rc-field-ir.json" \
  2>/dev/null

$UV xtrace-slice --expand-refs \
  --input "$OUT/rc-field-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-line "$FIELD_START" \
  --to "$FIXTURE_CLASS" \
  --to-line "$FIELD_SINK" \
  --output "$OUT/rc-field-sliced.json"

$UV reaching-conditions \
  --cfg "$OUT/rc-field-sliced.json" \
  --ir "$OUT/rc-field-ir.json" \
  --output "$OUT/rc-field.json"

assert_json_field "$OUT/rc-field.json" 'length' '1' \
  "fieldAccess produces one path"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[0].type == "implicit_null"' \
  "condition is implicit_null"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[0].polarity == "not_null"' \
  "implicit_null polarity is not_null"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[0].jimple | contains("OrderRepository") and contains("findById")' \
  "implicit_null jimple references OrderRepository.findById"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[0].class == "com.example.app.ReachingConditionsFixture"' \
  "implicit_null class is ReachingConditionsFixture"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[0].line == 32' \
  "implicit_null is at line 32"

# ── cross-slice $stack resolution (ternaryFieldAccess) ──────────────────────
# Both ternary branches assign the same $stack field-base temp in blocks that sit on lines
# BEFORE the invoke's line. Slicing to only the invoke's line drops those defining blocks from
# the CFG (and therefore from the stmt IDs reaching-conditions asks for) — resolving the
# implicit_null base correctly requires stack_def_index built from the FULL-method sidecar,
# not just the statements the slice kept. This is the guard for that requirement.

run_cfg_root "$OUT/rc-ternary-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-method ternaryFieldAccess \
  --ir-output "$OUT/rc-ternary-ir.json" \
  2>/dev/null

$UV xtrace-slice --expand-refs \
  --input "$OUT/rc-ternary-rooted.json" \
  --from "$FIXTURE_CLASS" \
  --from-line "$TERNARY_INVOKE_LINE" \
  --to "$FIXTURE_CLASS" \
  --to-line "$TERNARY_INVOKE_LINE" \
  --output "$OUT/rc-ternary-sliced.json"

$UV reaching-conditions \
  --cfg "$OUT/rc-ternary-sliced.json" \
  --ir "$OUT/rc-ternary-ir.json" \
  --output "$OUT/rc-ternary.json"

assert_json_field "$OUT/rc-ternary.json" 'length' '1' \
  "ternaryFieldAccess produces one path"

assert_json_contains "$OUT/rc-ternary.json" \
  '.[0].conditions[0].type == "implicit_null"' \
  "ternary condition is implicit_null"

assert_json_contains "$OUT/rc-ternary.json" \
  '.[0].conditions[0].jimple | contains("OrderRepository") and contains("findById")' \
  "ternary implicit_null jimple references OrderRepository.findById"

# The base must resolve to 'this.<...repo>' — proof the $stack temp (defined in a block the
# slice dropped) was resolved via the full-method sidecar, not left as an unresolved '$stackN'.
assert_json_contains "$OUT/rc-ternary.json" \
  '.[0].conditions[0].jimple | startswith("this.<com.example.app.ReachingConditionsFixture: com.example.app.OrderRepository repo>")' \
  "ternary implicit_null base resolves cross-slice \$stack to this.repo"

# Self-guard: prove the cross-slice property above is non-vacuous by asserting, structurally,
# that the $stack-defining JAssignStmts (both ternary branches, on lines BEFORE the invoke) are
# actually ABSENT from the sliced CFG. Without this, a future change that accidentally kept the
# def in the slice would still pass the assertions above trivially.
STACK_DEF_ABSENT_FROM_SLICE=$(jq -r --slurpfile ir "$OUT/rc-ternary-ir.json" '
  ($ir[0] | [to_entries[] | select(.value.jimple | test("^\\$stack[0-9]+ = this\\.")) | .key]) as $defs
  | [.trace.blocks[].stmts[].stmtId] as $sliced
  | ($defs | length > 0) and (($defs - $sliced) | length) == ($defs | length)
' "$OUT/rc-ternary-sliced.json")

if [ "$STACK_DEF_ABSENT_FROM_SLICE" = "true" ]; then
  pass "\$stack-defining JAssignStmts are absent from the sliced CFG (cross-slice property is non-vacuous)"
else
  fail "\$stack-defining JAssignStmts are absent from the sliced CFG" "expected 'true', got '$STACK_DEF_ABSENT_FROM_SLICE'"
fi

assert_json_field "$OUT/rc-ternary-sliced.json" '.trace.blocks[0].stmts | length' '2' \
  "sliced CFG keeps only the 2 invoke-line statements, not the ternary branch defs"

report
