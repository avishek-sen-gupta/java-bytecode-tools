#!/usr/bin/env bash
# Test: reaching-conditions enumerates paths and conditions.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "reaching-conditions"

FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

# Extract sink line numbers from fixture dump
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-fixture.json")

BRANCH_SIG="<${FIXTURE_CLASS}: void branchThenSink()>"
FIELD_SIG="<${FIXTURE_CLASS}: void fieldAccess()>"

# ── diamond CFG (branchThenSink) ────────────────────────────────────────────

echo "{\"sliceParams\":{\"fromClass\":\"$FIXTURE_CLASS\",\"method\":\"$BRANCH_SIG\",\"toLine\":$BRANCH_SINK}}" \
    | $B reaching-conditions --output "$OUT/reaching-branch.json"

assert_json_field "$OUT/reaching-branch.json" 'length' '2' \
    "branchThenSink produces two paths"

assert_json_contains "$OUT/reaching-branch.json" \
    '.[0] | has("path_index")' \
    "path has path_index field"

assert_json_contains "$OUT/reaching-branch.json" \
    '.[0] | has("conditions")' \
    "path has conditions field"

assert_json_contains "$OUT/reaching-branch.json" \
    '[.[].conditions[] | select(.type == "explicit")] | length >= 2' \
    "diamond paths have explicit conditions"

assert_json_contains "$OUT/reaching-branch.json" \
    '[.[].conditions[] | select(.type == "explicit") | .polarity] | (contains(["true"]) and contains(["false"]))' \
    "diamond paths have opposite polarities"

assert_json_contains "$OUT/reaching-branch.json" \
    '.[0].conditions[] | select(.type == "explicit") | (has("jimple") and has("source"))' \
    "explicit condition has jimple and source"

assert_json_contains "$OUT/reaching-branch.json" \
    '.[0].conditions[] | select(.type == "explicit") | (has("class") and has("line"))' \
    "explicit condition has class and line"

assert_json_contains "$OUT/reaching-branch.json" \
    '[.[].conditions[] | select(.type == "explicit") | .line] | all(. > 0)' \
    "explicit condition line numbers are positive"

# ── linear CFG with field dereference (fieldAccess) ─────────────────────────

echo "{\"sliceParams\":{\"fromClass\":\"$FIXTURE_CLASS\",\"method\":\"$FIELD_SIG\",\"toLine\":$FIELD_SINK}}" \
    | $B reaching-conditions --output "$OUT/reaching-field.json"

assert_json_field "$OUT/reaching-field.json" 'length' '1' \
    "fieldAccess produces one path"

assert_json_contains "$OUT/reaching-field.json" \
    '[.[].conditions[] | select(.type == "implicit_null")] | length >= 1' \
    "fieldAccess has implicit_null condition"

assert_json_contains "$OUT/reaching-field.json" \
    '.[0].conditions[] | select(.type == "implicit_null") | .polarity == "not_null"' \
    "implicit_null condition has not_null polarity"

assert_json_contains "$OUT/reaching-field.json" \
    '.[0].conditions[] | select(.type == "implicit_null") | (has("jimple") and has("source"))' \
    "implicit_null condition has jimple and source"

assert_json_contains "$OUT/reaching-field.json" \
    '.[0].conditions[] | select(.type == "implicit_null") | (has("class") and has("line"))' \
    "implicit_null condition has class and line"

assert_json_contains "$OUT/reaching-field.json" \
    '[.[].conditions[] | select(.type == "implicit_null") | .line] | all(. > 0)' \
    "implicit_null condition line numbers are positive"

report
