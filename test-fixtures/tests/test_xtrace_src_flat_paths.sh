#!/usr/bin/env bash
# Test: xtrace-src-flat-paths on REAL cfg-root -> xtrace-slice output.
#
# Its only CLI test fed it a hand-written single-method envelope, which agreed with whatever
# shape it was written in. Real output put the sink inside a callee (never found) and inlined
# every callee as all of its blocks, once per bytecode statement on the call line.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup
load_line_numbers

echo "xtrace-src-flat-paths (real cfg-root output)"

SVC=com.example.app.OrderService
REPO=com.example.app.JdbcOrderRepository
FIND_END=$(jq -r '.methods[] | select(.method == "findById") | .lineEnd' "$OUT/dump-repo.json")
# findById: `if (id <= 0) {` on FIND_BY_ID_LINE, `return null;` next, `return "order-" + id;` last
FIND_NULL_LINE=$((FIND_BY_ID_LINE + 1))

run_cfg_root "$OUT/fp-forward.json" --from "$SVC#processOrder" 2>/dev/null

flat_paths() {
    $UV xtrace-slice --expand-refs --input "$OUT/fp-forward.json" --from "$1" --to "$2" \
        | $UV xtrace-src-flat-paths --source-dir "$FIXTURE/src" 2>/dev/null
}

# A path as "Class:line[outcome]" tokens, so a whole path compares as one string.
render='[.paths[] | [.steps[] | "\(.class | split(".") | last):\(.line)\(if .branchOutcome then "[" + .branchOutcome + "]" else "" end)"] | join(" ")]'

# --- the sink is inside a callee ---------------------------------------------------------------
flat_paths "$SVC:$PROCESS_LINE" "$REPO:$FIND_BY_ID_LINE" > "$OUT/fp-cross.json" || true
GOT=$(jq -c "$render" "$OUT/fp-cross.json" 2>/dev/null)
WANT="[\"OrderService:$PROCESS_LINE JdbcOrderRepository:$FIND_BY_ID_LINE\"]"
if [ "$GOT" = "$WANT" ]; then
    pass "a sink inside a callee is reached through the call site"
else
    fail "a sink inside a callee is reached through the call site" "want $WANT got ${GOT:-<no output>}"
fi

# --- callees on the way are inlined as real paths, once per call -------------------------------
flat_paths "$SVC:$PROCESS_LINE" "$SVC:$PROCESS_END" > "$OUT/fp-intra.json" || true
NPATHS=$(jq '.paths | length' "$OUT/fp-intra.json" 2>/dev/null)
if [ "$NPATHS" = "2" ]; then
    pass "findById's two arms give two paths through processOrder"
else
    fail "findById's two arms give two paths through processOrder" "want 2 got ${NPATHS:-<no output>}"
fi

# Each path enters findById exactly once and takes exactly one of its arms.
ARMS=$(jq -c "[.paths[] | [.steps[] | select(.class == \"$REPO\" and (.line == $FIND_NULL_LINE or .line == $FIND_END)) | .line]] | sort" \
    "$OUT/fp-intra.json" 2>/dev/null)
if [ "$ARMS" = "[[$FIND_NULL_LINE],[$FIND_END]]" ]; then
    pass "each path takes exactly one arm of findById"
else
    fail "each path takes exactly one arm of findById" "want [[$FIND_NULL_LINE],[$FIND_END]] got ${ARMS:-<no output>}"
fi

ENTRIES=$(jq -c "[.paths[] | [.steps[] | select(.class == \"$REPO\" and .line == $FIND_BY_ID_LINE)] | length]" \
    "$OUT/fp-intra.json" 2>/dev/null)
if [ "$ENTRIES" = "[1,1]" ]; then
    pass "findById is inlined once per call, not once per statement on the call line"
else
    fail "findById is inlined once per call, not once per statement on the call line" "want [1,1] got ${ENTRIES:-<no output>}"
fi

# The arm taken matches its branch outcome: `id <= 0` true -> return null.
# save() is in the same class, so restrict to findById's own line range.
OUTCOMES=$(jq -c "[.paths[] | [.steps[] | select(.class == \"$REPO\" and .line >= $FIND_BY_ID_LINE and .line <= $FIND_END)] | [(.[] | select(.line == $FIND_BY_ID_LINE) | .branchOutcome), (.[-1].line)]] | sort" \
    "$OUT/fp-intra.json" 2>/dev/null)
if [ "$OUTCOMES" = "[[\"False\",$FIND_END],[\"True\",$FIND_NULL_LINE]]" ]; then
    pass "a callee branch outcome agrees with the arm the path takes"
else
    fail "a callee branch outcome agrees with the arm the path takes" "got ${OUTCOMES:-<no output>}"
fi

# --- every reported path is distinct, and has a source line --------------------------------------
EXC=com.example.app.ExceptionService
EXC_END=$(jq -r '.methods[] | select(.method == "handleException") | .lineEnd' "$OUT/dump-exc.json")
run_cfg_root "$OUT/fp-exc-forward.json" --from "$EXC#handleException" 2>/dev/null
$UV xtrace-slice --expand-refs --input "$OUT/fp-exc-forward.json" --from "$EXC:$EXCEPTION_LINE" --to "$EXC:$EXC_END" \
    | $UV xtrace-src-flat-paths --source-dir "$FIXTURE/src" > "$OUT/fp-exc.json" 2>/dev/null || true
COUNTS=$(jq -c '[(.paths | length), ([.paths[].steps] | unique | length)]' "$OUT/fp-exc.json" 2>/dev/null)
if [ -n "$COUNTS" ] && [ "$(jq '.[0] == .[1] and .[0] > 0' <<< "$COUNTS")" = "true" ]; then
    pass "handleException: every path reported is distinct ($COUNTS)"
else
    fail "handleException: every path reported is distinct" "[paths, distinct] = ${COUNTS:-<no output>}"
fi
NOLINE=$(jq '[.paths[].steps[] | select(.line < 1)] | length' "$OUT/fp-exc.json" 2>/dev/null)
if [ "$NOLINE" = "0" ]; then
    pass "no step lacks a source line"
else
    fail "no step lacks a source line" "${NOLINE:-<no output>} steps with line < 1"
fi

report
