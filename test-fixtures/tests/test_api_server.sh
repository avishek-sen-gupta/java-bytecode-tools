#!/usr/bin/env bash
# Integration test: starts the bytecode-api server and exercises all five endpoints.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

JAR="$REPO_ROOT/java/bytecode-api/target/bytecode-api-1.0-SNAPSHOT.jar"
PORT=18765

if [ ! -f "$JAR" ]; then
    echo "  ⚠ bytecode-api JAR not found at $JAR — skipping"
    exit 0
fi

echo "API server integration test"

# Start server in background
java -jar "$JAR" --classpath "$CP" --prefix com.example.app --port $PORT \
    >/dev/null 2>&1 &
SERVER_PID=$!
trap "kill $SERVER_PID 2>/dev/null || true" EXIT

# Wait for server to be ready (up to 30s).
# Use -s without -f so any HTTP response (including 400) counts as "server up".
# Exit code 7 = "failed to connect"; anything else means the server accepted the connection.
READY=0
for i in $(seq 1 30); do
    HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" \
        "http://localhost:$PORT/ftrace" \
        -H 'Content-Type: application/json' -d '{}' 2>/dev/null) || true
    if [ "${HTTP_CODE:-000}" != "000" ]; then
        READY=1; break
    fi
    sleep 1
done
if [ "$READY" -eq 0 ]; then
    fail "server startup" "server did not become ready within 30s"
    report; exit 1
fi

BASE="http://localhost:$PORT"
TMPDIR_TEST="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_TEST"; kill "$SERVER_PID" 2>/dev/null || true' EXIT

# /ftrace
curl -sf -X POST "$BASE/ftrace" \
    -H 'Content-Type: application/json' \
    -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder"}' \
    -o "$TMPDIR_TEST/ftrace.json"
assert_json_contains "$TMPDIR_TEST/ftrace.json" \
    '.trace | has("blocks")' "ftrace: trace has blocks"
assert_json_contains "$TMPDIR_TEST/ftrace.json" \
    'has("refIndex")' "ftrace: response has refIndex"

# /fw-calltree
curl -sf -X POST "$BASE/fw-calltree" \
    -H 'Content-Type: application/json' \
    -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder"}' \
    -o "$TMPDIR_TEST/fw.json"
assert_json_contains "$TMPDIR_TEST/fw.json" \
    '.nodes | length > 0' "fw-calltree: nodes non-empty"
assert_json_contains "$TMPDIR_TEST/fw.json" \
    '.metadata.tool == "calltree"' "fw-calltree: metadata.tool is calltree"

# /rev-calltree
curl -sf -X POST "$BASE/rev-calltree" \
    -H 'Content-Type: application/json' \
    -d '{"to_class":"com.example.app.OrderService","to_method":"processOrder","max_depth":5,"max_chains":10}' \
    -o "$TMPDIR_TEST/rev.json"
assert_json_contains "$TMPDIR_TEST/rev.json" \
    '.metadata.tool == "rev-calltree"' "rev-calltree: metadata.tool is rev-calltree"
assert_json_contains "$TMPDIR_TEST/rev.json" \
    'has("nodes")' "rev-calltree: response has nodes"

# /ddg-local-var-scoped
curl -sf -X POST "$BASE/ddg-local-var-scoped" \
    -H 'Content-Type: application/json' \
    -d '{
      "entry_class": "com.example.app.VarReassignService",
      "entry_method": "sanitize",
      "seed_method": "<com.example.app.VarReassignService: java.lang.String sanitize(java.lang.String)>",
      "local_var": "value"
    }' \
    -o "$TMPDIR_TEST/ddg.json"
assert_json_contains "$TMPDIR_TEST/ddg.json" \
    'has("nodes")' "ddg-local-var-scoped: response has nodes"
assert_json_contains "$TMPDIR_TEST/ddg.json" \
    'has("edges")' "ddg-local-var-scoped: response has edges"

# /reaching-conditions
curl -sf -X POST "$BASE/reaching-conditions" \
    -H 'Content-Type: application/json' \
    -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder","to_line":23}' \
    -o "$TMPDIR_TEST/rc.json"
assert_json_contains "$TMPDIR_TEST/rc.json" \
    '. | type == "array"' "reaching-conditions: response is array"

report
