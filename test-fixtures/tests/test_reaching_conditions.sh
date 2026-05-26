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

assert_json_contains "$OUT/rc-branch.json" \
  '.[0] | has("path_index")' \
  "path has path_index field"

assert_json_contains "$OUT/rc-branch.json" \
  '.[0] | has("conditions")' \
  "path has conditions field"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit")] | length >= 2' \
  "diamond paths have explicit conditions"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .polarity] | (contains(["true"]) and contains(["false"]))' \
  "diamond paths have opposite polarities"

assert_json_contains "$OUT/rc-branch.json" \
  '.[0].conditions[] | select(.type == "explicit") | (has("jimple") and has("source"))' \
  "explicit condition has jimple and source"

assert_json_contains "$OUT/rc-branch.json" \
  '[.[].conditions[] | select(.type == "explicit") | .line] | all(. > 0)' \
  "explicit condition line numbers are positive"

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
  '[.[].conditions[] | select(.type == "implicit_null")] | length >= 1' \
  "fieldAccess has implicit_null condition"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[] | select(.type == "implicit_null") | .polarity == "not_null"' \
  "implicit_null condition has not_null polarity"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions[] | select(.type == "implicit_null") | (has("jimple") and has("source"))' \
  "implicit_null condition has jimple and source"

assert_json_contains "$OUT/rc-field.json" \
  '[.[].conditions[] | select(.type == "implicit_null") | .line] | all(. > 0)' \
  "implicit_null condition line numbers are positive"

report
