#!/usr/bin/env bash
# Test: ftrace-reaching-conditions2 produces per-path conditions from intra-slice + IR sidecar.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "ftrace-reaching-conditions2"

FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

BRANCH_START=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineStart' "$OUT/dump-fixture.json")
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-fixture.json")
FIELD_START=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineStart' "$OUT/dump-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-fixture.json")

# ── branchThenSink: diamond CFG with explicit conditions ─────────────────────

run_xtrace "$OUT/rc2-branch-trace.json" "$OUT/rc2-branch-sidecar.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$FIXTURE_CLASS" --from-method branchThenSink \
  2>/dev/null

$UV xtrace-slice \
  --input "$OUT/rc2-branch-trace.json" \
  --from "$FIXTURE_CLASS" \
  --to "$FIXTURE_CLASS" \
  --from-line "$BRANCH_START" \
  --to-line "$BRANCH_SINK" \
  --output "$OUT/rc2-branch-slice.json"

$UV ftrace-reaching-conditions2 \
  --cfg "$OUT/rc2-branch-slice.json" \
  --ir "$OUT/rc2-branch-sidecar.json" \
  --output "$OUT/rc2-branch-result.json"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '. | type == "array"' \
  "branchThenSink: output is a JSON array"

assert_json_contains "$OUT/rc2-branch-result.json" \
  'length >= 1' \
  "branchThenSink: at least one path returned"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '.[0] | has("path_index") and has("conditions")' \
  "branchThenSink: path entry has path_index and conditions"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit")] | length >= 1' \
  "branchThenSink: at least one explicit condition"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit") | .polarity] | (contains(["true"]) and contains(["false"]))' \
  "branchThenSink: explicit conditions include both true and false polarities"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit") | has("type") and has("jimple") and has("source") and has("sourceName") and has("polarity") and has("class") and has("line")] | all' \
  "branchThenSink: every explicit condition has all required fields"

# ── fieldAccess: virtual invoke produces implicit_null condition ──────────────

run_xtrace "$OUT/rc2-field-trace.json" "$OUT/rc2-field-sidecar.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$FIXTURE_CLASS" --from-method fieldAccess \
  2>/dev/null

$UV xtrace-slice \
  --input "$OUT/rc2-field-trace.json" \
  --from "$FIXTURE_CLASS" \
  --to "$FIXTURE_CLASS" \
  --from-line "$FIELD_START" \
  --to-line "$FIELD_SINK" \
  --output "$OUT/rc2-field-slice.json"

$UV ftrace-reaching-conditions2 \
  --cfg "$OUT/rc2-field-slice.json" \
  --ir "$OUT/rc2-field-sidecar.json" \
  --output "$OUT/rc2-field-result.json"

assert_json_contains "$OUT/rc2-field-result.json" \
  'length >= 1' \
  "fieldAccess: at least one path returned"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | select(.type == "implicit_null")] | length >= 1' \
  "fieldAccess: at least one implicit_null condition"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | select(.type == "implicit_null") | .polarity == "not_null"] | all' \
  "fieldAccess: all implicit_null conditions have not_null polarity"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | has("type") and has("jimple") and has("source") and has("sourceName") and has("polarity") and has("class") and has("line")] | all' \
  "fieldAccess: every condition has all required fields"

report
