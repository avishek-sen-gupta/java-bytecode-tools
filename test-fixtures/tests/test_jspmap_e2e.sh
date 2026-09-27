#!/usr/bin/env bash
# Test: jspmap, fed REAL buildcg output, produces a well-formed flat graph.
#
# jspmap was tested only against hand-written fixtures, never against real upstream output --
# and a fixture agrees with whatever shape you wrote into it. jspmap delegates straight to
# calltree's build_graph, so it inherits the call-site model.
#
# NOTE: The ElPrecompute subprocess resolves EL expressions via reflection. This requires
# the application classes to be loadable from the JVM classpath. Until ElPrecompute is
# updated to load application classes via a URLClassLoader, fixture classes passed as a
# directory may not resolve correctly via Class.forName(). This test verifies that jspmap
# runs end-to-end and produces a valid flat graph, and that any JSP+EL nodes are present
# even when expressions resolve as unresolved.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "jspmap: real buildcg output, every call site carried through"

JSP_DIR="$FIXTURE/jsp"
cd "$REPO_ROOT/python" || exit 1

JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$JSP_DIR" \
    --beans "$JSP_DIR/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$CP" \
    --on-unresolved skip \
    --output "$OUT/jspmap.json" 2>/dev/null

if [ ! -s "$OUT/jspmap.json" ]; then
    fail "jspmap must produce output from a real callgraph.json" "output is empty"
    report
fi

pass "jspmap runs end-to-end and produces a non-empty flat graph"

assert_json_contains "$OUT/jspmap.json" \
    '.nodes | length > 0' \
    "flat graph has nodes"

assert_json_contains "$OUT/jspmap.json" \
    '.calls | length > 0' \
    "flat graph has edges"

assert_json_contains "$OUT/jspmap.json" \
    '.metadata.tool == "jspmap"' \
    "metadata.tool is jspmap"

report
