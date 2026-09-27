#!/usr/bin/env bash
# Test: jspmap, fed REAL buildcg output, produces a well-formed flat graph.
#
# jspmap was tested only against hand-written fixtures, never against real upstream output --
# and a fixture agrees with whatever shape you wrote into it. jspmap delegates straight to
# calltree's build_graph, so it inherits the call-site model.
#
# The JSP binds an EL action to CallSiteFixture.sameLineTwiceAction, which invokes trim() TWICE on
# ONE source line. Two invokes on one line are distinguishable ONLY by callSiteStmtId: if the
# collapse ever comes back, exactly this assertion breaks.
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

# The EL action #{callSiteFixture.sameLineTwiceAction} must reach the bean method through the CG
assert_json_contains "$OUT/jspmap.json" \
    '[.calls[] | select(.to | contains("sameLineTwiceAction"))] | length > 0' \
    "the EL action reaches the bean method through the real call graph"

# sameLineTwiceAction calls trim twice on ONE source line — both call sites must survive
TRIM=$(jq '[.calls[] | select(.to | contains("trim"))] | length' "$OUT/jspmap.json")
if [ "$TRIM" -ge 2 ]; then
    pass "both same-line call sites survive the JSP -> bean -> callee walk ($TRIM)"
else
    fail "jspmap collapsed a call site" "expected >= 2 trim edges, got $TRIM"
fi
DISTINCT=$(jq '[.calls[] | select(.to | contains("trim")) | .callSiteStmtId] | unique | length' \
    "$OUT/jspmap.json")
if [ "$DISTINCT" -ge 2 ]; then
    pass "the two same-line call sites carry DISTINCT callSiteStmtIds ($DISTINCT)"
else
    fail "same-line call sites are indistinguishable" \
        "expected >= 2 distinct callSiteStmtId, got $DISTINCT"
fi

# --- The reason-code split, on real bytecode -------------------------------------------------
# The DEFAULT mode must survive a dataTable var alias (#{row.label}): 'row' is not a registered
# bean and never can be. Before the reason-code split this exited 1 on exactly this input.
JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$JSP_DIR" \
    --beans "$JSP_DIR/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$CP" \
    --output "$OUT/jspmap-default.json" 2>/dev/null

if [ -s "$OUT/jspmap-default.json" ]; then
    pass "the DEFAULT --on-unresolved mode survives a dataTable var alias"
else
    fail "default mode aborted on an unregisterable var alias" "no output produced"
    report
fi

assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "unknown_bean")] | length > 0' \
    "the var alias is recorded as unknown_bean, not treated as fatal"

# Neither of these may be fatal. #{bean.class} names Object.getClass and #{bean.remove(1)} names a
# method that plainly exists -- routing either onto no_such_member re-creates the very defect the
# reason-code split exists to remove, and the default-mode run above is the gate for it.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "implicit_property")] | length > 0' \
    "the implicit class property is implicit_property, not a fatal missing member"

assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[]
      | select(.reason_code == "method_with_arguments")] | length > 0' \
    "an EL 2.2 invocation with arguments is method_with_arguments, not a fatal missing member"

assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "no_such_member")] | length == 0' \
    "and nothing in the fixture lands on the one fatal code"

# A trailing index needs no element type: Map<String,Object> has no useful value type, but
# getAttrs() is the method the container invokes, so that edge must exist rather than be discarded.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("getAttrs"))] | length > 0' \
    "a trailing index on an opaque map still grafts the collection getter"

assert_json_contains "$OUT/jspmap-default.json" \
    '.metadata.unresolved_counts.checked > 0' \
    "unresolved counts carry the population that was checked"

assert_json_contains "$OUT/jspmap-default.json" \
    '.metadata.beans_unreadable == 0' \
    "every registered bean is readable, so a wrong --classpath cannot look like clean output"

# Declarer identity: inheritedAction is declared on ElFixtureBase, so its Soot signature is
# ElFixtureBase's. Looked up under ElFixture it matched nothing and the traversal was lost.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("ElFixtureBase: void inheritedAction"))] | length > 0' \
    "an action declared on a BASE class resolves through the real call graph"

assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("ElSink: void consume"))] | length > 0' \
    "and its forward traversal reaches the sink it calls"

# A void terminal behind an index: classified 'value' it got a leaf edge and no traversal at all.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.nodes[] | select(.node_type == "el_expression")
      | select(.method == "#{elFixture.rows[0].delete}")
      | select(.kind == "action")] | length == 1' \
    "a void terminal behind an index is an action, not a value"

# Generic base: rows is List<T>, with T bound to ElRow by 'ElFixture extends ElFixtureBase<ElRow>'.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.nodes[] | select(.method == "#{elFixture.rows[0].label}")
      | .chain[] | select(.step == "index")
      | select(.resolved_type == "com.example.app.ElRow")] | length > 0' \
    "a type variable bound by the concrete superclass resolves"

# A gate that can actually fail: point --classpath at a directory with no application classes and
# assert the failure count is NON-ZERO. Asserting '== 0' on a good run passes even if ElPrecompute
# stops emitting the field at all, since jspmap defaults it to 0.
WRONGCP="$OUT/empty-classpath"
mkdir -p "$WRONGCP"
JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$JSP_DIR" \
    --beans "$JSP_DIR/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$WRONGCP" \
    --on-unresolved skip \
    --output "$OUT/jspmap-wrongcp.json" 2>/dev/null

assert_json_contains "$OUT/jspmap-wrongcp.json" \
    '.metadata.beans_unreadable > 0' \
    "a --classpath without the application reports beans_unreadable > 0"

assert_json_contains "$OUT/jspmap-wrongcp.json" \
    '.metadata.beans_unreadable == .metadata.bean_count' \
    "and it reports that EVERY bean was unreadable, not just some"

# --- A bean whose SUPERCLASS lives in a jar this run does not get -----------------------------
# The base class is compiled into a jar, the subclass is compiled AGAINST that jar, and the jar
# is then withheld from --classpath. Class.forName on the subclass fails during linking, but its
# own class file is on disk and its own method table is intact.
DSRC="$OUT/detached-src/com/example/app"
mkdir -p "$DSRC" "$OUT/detached-base" "$OUT/detached-classes" "$OUT/detached-jsp"

cat > "$DSRC/ElDetachedBase.java" <<'JAVA'
package com.example.app;

/** Compiled into a side jar that this test deliberately does not pass to --classpath. */
public class ElDetachedBase {
  public String getFromTheAbsentJar() {
    return "unreachable";
  }
}
JAVA

cat > "$DSRC/ElDetachedBean.java" <<'JAVA'
package com.example.app;

/** Its own members are readable; its SUPERCLASS is not. */
public class ElDetachedBean extends ElDetachedBase {
  public String getStillReadable() {
    return "readable";
  }
}
JAVA

javac --release 21 -d "$OUT/detached-base" "$DSRC/ElDetachedBase.java" 2>/dev/null
(cd "$OUT/detached-base" && jar cf "$OUT/detached.jar" com) 2>/dev/null
javac --release 21 -cp "$OUT/detached.jar" -d "$OUT/detached-classes" \
    "$DSRC/ElDetachedBean.java" 2>/dev/null

printf '{"beans":{"detachedBean":{"fqcn":"com.example.app.ElDetachedBean","scope":"request","framework":"jsf","wiring":{},"metadata":{"entry_points":[]}}}}' \
    > "$OUT/detached-jsp/beans.json"
printf '<p>#{detachedBean.stillReadable}</p>\n<p>#{detachedBean.fromTheAbsentJar}</p>\n' \
    > "$OUT/detached-jsp/detached.jsp"

JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$OUT/detached-jsp" \
    --beans "$OUT/detached-jsp/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$OUT/detached-classes" \
    --on-unresolved skip \
    --output "$OUT/jspmap-detached.json" 2>/dev/null

assert_json_contains "$OUT/jspmap-detached.json" \
    '.metadata.beans_read_from_class_file == 1' \
    "a bean whose superclass is absent is read from its class file, not counted a failure"

assert_json_contains "$OUT/jspmap-detached.json" \
    '.metadata.beans_unreadable == 0' \
    "and it is not counted unreadable, because its own class file is right there"

assert_json_contains "$OUT/jspmap-detached.json" \
    '[.nodes[] | select(.method == "#{detachedBean.stillReadable}")
      | select(.kind == "value")] | length == 1' \
    "the member it declares ITSELF still resolves"

assert_json_contains "$OUT/jspmap-detached.json" \
    '[.metadata.unresolved_expressions[]
      | select(.expression == "#{detachedBean.fromTheAbsentJar}")
      | select(.reason_code == "unresolvable_class")] | length == 1' \
    "the member on the absent superclass says so, rather than claiming no such member"

assert_json_contains "$OUT/jspmap-detached.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "unknown_bean")] | length == 0' \
    "a registered bean is never reported as an unregistered alias"

report
