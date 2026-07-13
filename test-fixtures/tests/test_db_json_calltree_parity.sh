#!/usr/bin/env bash
# Test: the JSON-backed and DuckDB-backed calltree backends agree, EDGE FOR EDGE,
# on real buildcg + build-index output.
#
# This is the hole that hid the bugs. db-index was tested ONLY against hand-written
# TSV fixtures, never against real upstream output -- and a fixture agrees with
# whatever shape you wrote into it. Two real bugs lived here, green, for a long time:
#
#   * load_callsites did MIN(line) GROUP BY (caller, callee), collapsing N call sites
#     into one line and discarding stmt_id -- the same collapse the JSON path had, even
#     though the DuckDB `invocation` table was keyed on stmt_id all along.
#   * load_callees was NOT deduplicated (one row per invocation) while the JSON `callees`
#     map IS. The two backends silently disagreed on shape; MIN(line) masked it.
#
# The fixture's own unit tests could not see either: no fixture caller invoked the same
# callee twice. CallSiteFixture.sameLineTwice does exactly that.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "db-index: JSON and DuckDB calltree backends agree on real output"

CLS="com.example.app.CallSiteFixture"
METHOD="sameLineTwice"

cd "$REPO_ROOT/python" || exit 1

uv run calltree -g "$OUT/callgraph.json" \
    --from-class "$CLS" --from-method "$METHOD" \
    --output "$OUT/parity-json.json" 2>/dev/null

uv run db-fw-calltree --db "$OUT/codebase.db" \
    --class "$CLS" --method "$METHOD" \
    --output "$OUT/parity-db.json" 2>/dev/null

if [ ! -s "$OUT/parity-json.json" ] || [ ! -s "$OUT/parity-db.json" ]; then
    fail "both backends must produce output" "one of them is empty"
    report
fi

# A call site is an invoke STATEMENT: the edge identity is (from, to, callSiteStmtId).
# Comparing on (from, to) alone is what let three of a pair's four call sites vanish
# unnoticed -- do not weaken this key.
EDGE_KEY='[.calls[] | {f: .from, t: .to, s: (.callSiteStmtId // "")}] | sort | @json'

JSON_EDGES=$(jq -r "$EDGE_KEY" "$OUT/parity-json.json")
DB_EDGES=$(jq -r "$EDGE_KEY" "$OUT/parity-db.json")

if [ "$JSON_EDGES" = "$DB_EDGES" ]; then
    pass "JSON and DuckDB backends emit identical (from, to, callSiteStmtId) edge sets"
else
    fail "JSON and DuckDB calltree backends diverge" \
        "$(diff <(echo "$JSON_EDGES" | jq -S .) <(echo "$DB_EDGES" | jq -S .) | head -8)"
fi

# The repeated-callee case, end to end, through BOTH backends.
TRIM_JSON=$(jq '[.calls[] | select(.to | contains("trim"))] | length' "$OUT/parity-json.json")
TRIM_DB=$(jq '[.calls[] | select(.to | contains("trim"))] | length' "$OUT/parity-db.json")

if [ "$TRIM_JSON" -ge 2 ] && [ "$TRIM_DB" -ge 2 ]; then
    pass "sameLineTwice calls trim twice on one line: both backends emit both call sites ($TRIM_JSON / $TRIM_DB)"
else
    fail "a call site was collapsed" \
        "expected >= 2 trim edges from each backend, got json=$TRIM_JSON db=$TRIM_DB"
fi

# Two invokes on ONE line: distinguishable ONLY by stmtId. If the ids are not distinct,
# the two call sites are indistinguishable and the collapse is back.
DISTINCT=$(jq '[.calls[] | select(.to | contains("trim")) | .callSiteStmtId] | unique | length' \
    "$OUT/parity-json.json")
if [ "$DISTINCT" -ge 2 ]; then
    pass "the two same-line call sites carry DISTINCT callSiteStmtIds ($DISTINCT)"
else
    fail "same-line call sites are not distinguishable" \
        "expected >= 2 distinct callSiteStmtId, got $DISTINCT"
fi

report
