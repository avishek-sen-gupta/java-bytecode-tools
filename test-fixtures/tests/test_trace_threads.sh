#!/usr/bin/env bash
# Test: threads and unwinding end to end -- agent NDJSON through walk, project, fold, narrate.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

echo "trace_threads"

AGENT="$REPO_ROOT/logging-agent/target/logging-agent-1.0.jar"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ ! -f "$AGENT" ]; then
    echo "  Building logging-agent (mvn package)…"
    (cd "$REPO_ROOT/logging-agent" && mvn -q package -DskipTests)
fi

javac --release 21 -g -d "$WORK/classes" "$FIXTURE/src/com/example/app/ThreadedUnwindDemo.java"

cat > "$WORK/patterns.json" <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.ThreadedUnwindDemo"],
  "opaque_call_patterns": ["java\\..*"]
}
JSON

java -javaagent:"$AGENT"=class_patterns="$WORK/patterns.json" \
     -Xbootclasspath/a:"$AGENT" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.output="$WORK/trace.ndjson" \
     -cp "$WORK/classes" com.example.app.ThreadedUnwindDemo

$UV trace-walk    --input "$WORK/trace.ndjson" --output "$WORK/walk.jsonl"
$UV trace-project --input "$WORK/walk.jsonl" --source-dir "$FIXTURE/src" --output "$WORK/proj.jsonl"
$UV trace-fold    --input "$WORK/proj.jsonl" --output "$WORK/fold.jsonl"
$UV trace-narrate --input "$WORK/fold.jsonl" --output "$WORK/narrated.txt"

assert_json_field <(jq -sc '[.[] | select(.n=="inv" and has("thread")) | .thread.name]' "$WORK/walk.jsonl") \
    'join(",")' "first,second,main" "one root per thread, in post-order"
assert_json_field <(jq -sc '[.[] | select(.n=="inv" and .method.method=="bottom") | "\(.exitKind) \(.exception)"]' "$WORK/walk.jsonl") \
    'join(",")' "threw java.lang.IllegalStateException,threw java.lang.IllegalStateException" \
    "bottom unwinds on both threads"
assert_json_field <(jq -sc '[.[] | select(.n=="inv" and .method.method=="work") | .exitKind]' "$WORK/walk.jsonl") \
    'join(",")' "normal,normal" "work catches and returns on both threads"

assert_file_contains <(grep '^Thread ' "$WORK/narrated.txt" | sed 's/ ([0-9]*)$//' | paste -sd, -) \
    "^Thread first,Thread second,Thread main$" "narration heads each thread once, in root order"
assert_file_contains <(grep -c '^ *com\.example\.app\.ThreadedUnwindDemo\.bottom()V \[threw java\.lang\.IllegalStateException\]$' "$WORK/narrated.txt") \
    "^2$" "narration marks bottom as threw, once per thread"
assert_file_contains <(grep -c '^ *com\.example\.app\.ThreadedUnwindDemo\.middle()V \[threw java\.lang\.IllegalStateException\]$' "$WORK/narrated.txt") \
    "^2$" "narration marks middle as threw, once per thread"

report
