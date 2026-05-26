#!/usr/bin/env bash
# Test: reaching-conditions (Python) enumerates per-path conditions via cfg-index pipeline.
# Pipeline: cfg-index --stmt-ast-output → cfg-root → xtrace-slice (intra) → reaching-conditions
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "reaching-conditions (Python)"

FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

# Extract line numbers from fixture dump
BRANCH_START=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineStart' "$OUT/dump-fixture.json")
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-fixture.json")
FIELD_START=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineStart' "$OUT/dump-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-fixture.json")

# ── diamond CFG (branchThenSink) ────────────────────────────────────────────

$UV cfg-root \
  --input "$OUT/cfg-index.json" \
  --from "$FIXTURE_CLASS" \
  --from-method branchThenSink \
  --output "$OUT/rc-branch-rooted.json" \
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
  --ir "$OUT/stmt-ast.json" \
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

$UV cfg-root \
  --input "$OUT/cfg-index.json" \
  --from "$FIXTURE_CLASS" \
  --from-method fieldAccess \
  --output "$OUT/rc-field-rooted.json" \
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
  --ir "$OUT/stmt-ast.json" \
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

report
