#!/usr/bin/env bash
# Test: the trace pipeline end to end -- agent NDJSON through walk, project, fold, narrate.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

echo "trace_pipeline"

AGENT="$REPO_ROOT/logging-agent/target/logging-agent-1.0.jar"
SRC="$FIXTURE/src/com/example/app"
HOOK_SRC="$FIXTURE/src-agent/com/example/app"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ ! -f "$AGENT" ]; then
    echo "  Building logging-agent (mvn package)…"
    (cd "$REPO_ROOT/logging-agent" && mvn -q package -DskipTests)
fi

# TraceMapHook needs the agent jar to compile, so it lives outside the fixture tree that
# run-all-tests.sh, build.sh and lib-test.sh all compile with a bare javac.
javac --release 21 -g -cp "$AGENT" -d "$WORK/classes" \
    "$SRC/TraceDemo.java" "$HOOK_SRC/TraceMapHook.java"

cat > "$WORK/patterns.json" <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.TraceDemo"],
  "opaque_call_patterns": ["java\\..*"],
  "method_patterns": ["prepareStatement"]
}
JSON

java -javaagent:"$AGENT"=class_patterns="$WORK/patterns.json" \
     -Xbootclasspath/a:"$AGENT" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.branch=true \
     -Dlogging.agent.hook=com.example.app.TraceMapHook \
     -cp "$WORK/classes" com.example.app.TraceDemo 2> "$WORK/trace.ndjson"

$UV trace-walk    --input "$WORK/trace.ndjson" --output "$WORK/walk.jsonl"
$UV trace-project --input "$WORK/walk.jsonl" --source-dir "$FIXTURE/src" --output "$WORK/proj.jsonl"
$UV trace-fold    --input "$WORK/proj.jsonl" --output "$WORK/fold.jsonl"
$UV trace-narrate --input "$WORK/fold.jsonl" --output "$WORK/narrated.txt"

# Post-order: an edge's target must already be written and its source must not be yet. Both halves
# matter -- read_nodes releases an edge when its source node arrives, so an edge written after its
# source is not out of order in some abstract sense, it is an edge every consumer silently drops.
# Checked on the folded stream as well as the walk, because trace-fold rewrites edge positions.
#
# The population is counted by jq, not by grepping for `"e": "`: that pattern depends on
# json.dumps' default key/value spacing, and a writer that passed `separators` would leave the gate
# reporting "0 edges checked" and passing. The match is anchored and demands a non-zero population
# for the same reason -- an unanchored "0 / " also accepts 10 / 105 and 100 / 105.
for stage in walk fold; do
    violations=$(jq -rc 'if has("e") then "e \(.from) \(.to)" else "n \(.id)" end' \
        "$WORK/$stage.jsonl" | awk '
        $1=="n"{seen[$2]=1}
        $1=="e"{if(!($3 in seen) || ($2 in seen)) bad++}
        END{print bad+0}')
    total=$(jq -c 'select(has("e"))' "$WORK/$stage.jsonl" | wc -l | tr -d ' ')
    assert_file_contains <(echo "$violations / $total") "^0 / [1-9]" \
        "$stage: every edge sits after its target and before its source ($total edges checked)"
done

assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '.decisions[0].iterations' "100" "the loop ran 100 iterations"
assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '.decisions[0].distinctPasses' "3" "the loop folds to three distinct runs"
assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '[.decisions[0].runs[] | "\(.first)-\(.last)"] | join(",")' "1-37,38-38,39-100" \
    "the anomaly is the 38th pass, not the 37th"

assert_json_field <(jq -sc '[.[] | select(.n=="sql")] | .[0]' "$WORK/fold.jsonl") \
    '.text' "select 1 from dual" "the sql node carries its statement"
assert_json_field <(jq -sc '[.[] | select(.n=="hook")] | .[0]' "$WORK/fold.jsonl") \
    '.payload.map' "Screen37" "the hook node carries its payload"

# The whole header, not just "loop:for": that string is the construct kind and reaches the file
# even when the loop is never rendered as a loop. The iteration count only appears if it was.
assert_file_contains "$WORK/narrated.txt" "loop:for (i < limit) @20 ×100" \
    "narration shows the loop and its iteration count"

report
