# DDG Slice Value-Flow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop a backward slice of one argument from reporting string constants that belong to an
unrelated receiver's construction chain.

**Architecture:** Two facts are computed once from the SootUp Jimple AST in the producer that holds
it (`DdgInterCfgMethodGraphBuilder`) and carried on `DdgNode` as typed data: the local a statement
defines, and the locals it uses *solely* as a base or receiver. `DdgSliceBuilder` then stops
expanding past a constant argument, and skips incoming LOCAL edges that feed only a base. The slicer
derives nothing and parses no statement text.

**Tech Stack:** Java 21, SootUp (Jimple AST), Jackson (artifact serialisation), JUnit 5, Maven;
bash E2E via `test-fixtures/run-e2e.sh`.

**Spec:** `docs/superpowers/specs/2026-09-30-ddg-slice-value-flow-design.md`

## Global Constraints

- **No statement-text parsing in any new code.** No `indexOf`, `substring`, `startsWith`, `split`,
  or regex against `DdgNode.stmt()` or `Stmt.toString()`. Every fact comes from the Jimple AST in a
  producer, or from a typed field on `DdgNode`. `stmt` stays in the artifact as the human-readable
  rendering; nothing parses it.
- **No nulls.** New `DdgNode` components use the null object pattern: `""` for absent strings,
  `List.of()` for absent collections. No `Optional` in signatures, no `!= null` guards on the new
  fields.
- **Java fixture classes compile at `--release 21`** — pinned, because SootUp's ASM cannot read
  class files newer than major 65 and silently *skips* classes it cannot read.
- **Never `--no-verify`.** The pre-commit hooks run google-java-format, Talisman, pyright, the
  terminology guard and the full Java + Python + E2E suite. A red test cannot be committed, which is
  why each fixture lands in the same commit as the test that exercises it.
- **Client confidentiality.** Fixtures are synthetic and generically named. If Talisman or the
  terminology guard fires, stop and ask — do not reword until it passes, and do not edit an existing
  `.talismanrc` entry (append at the end only).
- **`git diff --cached --name-only` before every commit**, and read it.

## Review Focus

Input classes the spec implies but no task's tests would otherwise exercise, most likely to bite
first:

1. **A statement with no invoke and no field reference** (`i1 = i0 + 1`) — `baseOnlyLocals` must be
   empty, not throw. Pinned in Task 1, Step 1b.
2. **A static invoke** (`staticinvoke <C: m()>(x)`) — has arguments but no base, so
   `AbstractInstanceInvokeExpr` does not match; must yield no base-only locals rather than
   misattributing the first argument. Pinned in Task 1, Step 6.
3. **A local that is both receiver and argument** (`$x = virtualinvoke $a.foo($a)`) — carries value,
   so it must **not** be excluded. Pinned in Task 1, Step 9 and Task 3, Step 5.
4. **A constant-argument call site reachable by a second, non-CONST_PARAM route** — Change A must
   mark the edge terminal, not the node finished, or that node loses its legitimate expansion.
   Pinned in Task 2, Step 6.
5. **An identity statement** (`this := @this`, `p := @parameter0`) — defines a local but has no
   right-hand operand to inspect; `definedLocal` must still be populated. Pinned in Task 1, Step 3.

---

## File Structure

| File | Responsibility | Change |
|---|---|---|
| `java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/DdgNode.java` | artifact node record | add `definedLocal`, `baseOnlyLocals` |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilder.java` | builds nodes from the AST | compute both new fields |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java` | backward walk | CONST_PARAM terminal; base-only exclusion |
| `test-fixtures/src/com/example/app/BaseOnlyFixture.java` | one method per shape `baseOnlyLocals` must classify | create |
| `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilderTest.java` | unit tests for the new fields | **replace** — its two existing tests cannot fail |
| `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgSliceBuilderTest.java` | unit tests for the walk | extend |
| `test-fixtures/src/com/example/app/ReceiverConflationFixture.java` | receiver-chain leak fixture | create |
| `test-fixtures/src/com/example/app/HeapReceiverFixture.java` | field-read receiver leak fixture | create |
| `test-fixtures/tests/test_receiver_conflation_slice.sh` | E2E for both fixtures | create |
| `test-fixtures/tests/test_const_param_slice.sh` | existing constant-slice E2E | invert its bug-asserting comment |

`DdgNode` is a record with 11 components and gains 2. Every construction site must be updated;
there are 2 in main code and several in tests. The compiler finds them all — and only 2 sites read
the existing operand maps, both in `DdgSliceBuilder`, so this is a narrow change despite touching a
shared record.

---

### Task 1: AST-derived `definedLocal` and `baseOnlyLocals` on `DdgNode`

**Files:**
- Modify: `java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/DdgNode.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilder.java:39-84`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilderTest.java`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `DdgNode.definedLocal()` returning `String` (`""` when the statement defines no local)
  and `DdgNode.baseOnlyLocals()` returning `List<String>` (empty when none). Tasks 2 and 3 read both.

- [ ] **Step 1: Add the fixture the unit tests read, and the harness to read it**

The existing `DdgInterCfgMethodGraphBuilderTest` cannot help you: its two tests are
`assertTrue(true, "compound ID format verified via integration in Task 4")` and a record
construct-and-read-back. Both are gates that cannot fail, and the "Task 4" they cite does not exist.
**Delete both** and build real coverage here.

There is no `SootMethod` builder in that file, but `StmtAnalyzerTest:29-40` shows the established
pattern in this module: point a `JavaView` at `test-fixtures/classes` and pull the method out. The
five shapes under test do not all exist in the current corpus, so add a fixture that has exactly
them and nothing else.

Create `test-fixtures/src/com/example/app/BaseOnlyFixture.java`:

```java
package com.example.app;

/** One method per shape that {@code baseOnlyLocals} has to classify. */
public class BaseOnlyFixture {

  /** No invoke, no field ref: nothing is a base. */
  int add(int a, int b) {
    int c = a + b;
    return c;
  }

  /** staticinvoke: has an argument, has no receiver. */
  String viaStatic(String s) {
    return Helper.shout(s);
  }

  /** Instance invoke receiver, then a field read whose base is a separate local. */
  String viaReceiverAndField() {
    Holder h = holder();
    return h.label;
  }

  /** The same local as receiver AND argument: it carries value, so it is not base-only. */
  String bothRoles(Joiner j) {
    return j.join(j);
  }

  Holder holder() {
    return new Holder();
  }
}

class Helper {
  static String shout(String s) {
    return s.toUpperCase();
  }
}

class Holder {
  String label = "x";
}

class Joiner {
  String join(Joiner other) {
    return String.valueOf(other == this);
  }
}
```

Add the harness to `DdgInterCfgMethodGraphBuilderTest`, replacing the whole file body:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.DdgInterCfgMethodGraphBuilder.MethodDdgPayload;
import org.mojo.tools.bytecode.artifact.DdgNode;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class DdgInterCfgMethodGraphBuilderTest {

  private static final String FIXTURE = "com.example.app.BaseOnlyFixture";
  private static JavaView view;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
  }

  private static MethodDdgPayload payloadFor(String className, String methodName) {
    ClassType type = view.getIdentifierFactory().getClassType(className);
    JavaSootClass cls = view.getClass(type).orElseThrow();
    SootMethod method =
        cls.getMethods().stream()
            .filter(m -> m.getName().equals(methodName) && m.hasBody())
            .findFirst()
            .orElseThrow();
    return new DdgInterCfgMethodGraphBuilder(new StmtAnalyzer())
        .build(method, method.getSignature().toString());
  }

  /** The one node whose rendered statement contains `needle`. Fails loudly when not exactly one. */
  private static DdgNode only(MethodDdgPayload payload, String needle) {
    List<DdgNode> hits =
        payload.nodes().stream().filter(n -> n.stmt().contains(needle)).toList();
    assertEquals(1, hits.size(), "expected exactly one statement containing " + needle);
    return hits.get(0);
  }
}
```

`only` reads `stmt` to *locate* a node in a test; it never derives a fact from it. The facts under
assertion come from the typed fields.

- [ ] **Step 1b: Write the failing test for a statement with neither invoke nor field ref**

```java
  @Test
  void plainArithmeticHasNoBaseOnlyLocalsAndDefinesItsLhs() {
    MethodDdgPayload payload = payloadFor(FIXTURE, "add");

    DdgNode sum = only(payload, " + ");
    assertEquals(List.of(), sum.baseOnlyLocals(), "arithmetic has no receiver");
    assertFalse(sum.definedLocal().isEmpty(), "an assignment defines a local");
  }
```

- [ ] **Step 2: Run it to confirm it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgInterCfgMethodGraphBuilderTest`
Expected: FAIL to compile — `baseOnlyLocals()` and `definedLocal()` do not exist on `DdgNode`.

- [ ] **Step 3: Add the two components to `DdgNode`**

Append them last so positional construction elsewhere stays readable:

```java
public record DdgNode(
    String id,
    String method,
    String stmtId,
    String stmt,
    int line,
    StmtKind kind,
    Map<String, String> call,
    Map<String, Object> leftOp,
    Map<String, Object> rightOp,
    Map<String, Object> invokeExpr,
    Map<String, Object> returnOp,
    /** The local this statement assigns, or "" when it assigns none. From the Jimple AST. */
    String definedLocal,
    /**
     * Locals this statement uses ONLY as a base or receiver — the object acted upon, never a value
     * flowing in. Empty when there are none. A local appearing anywhere as a value is excluded.
     */
    List<String> baseOnlyLocals) {}
```

Populating `definedLocal` covers identity statements too (`this := @this`,
`p := @parameter0`): `JIdentityStmt.getLeftOp()` is a `Local`, so Step 4 handles them without a
special case.

- [ ] **Step 4: Compute both fields from the AST in the producer**

In `DdgInterCfgMethodGraphBuilder`, add these imports:

```java
import java.util.LinkedHashSet;
import java.util.Set;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.AbstractInstanceInvokeExpr;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.ref.JArrayRef;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
```

Add the two methods, and pass their results into the `new DdgNode(...)` call at line 51 as the two
new trailing arguments:

```java
  /** The local this statement assigns, straight off the AST. "" when it assigns none. */
  private String definedLocal(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign && assign.getLeftOp() instanceof Local local)
      return local.getName();
    if (stmt instanceof JIdentityStmt identity && identity.getLeftOp() instanceof Local local)
      return local.getName();
    return "";
  }

  /**
   * Locals used solely as a base or receiver.
   *
   * <p>The subtraction at the end is the whole point: in {@code $x = virtualinvoke $a.foo($a)} the
   * local {@code $a} is receiver AND argument, so it carries value and must not be listed. A
   * staticinvoke has arguments but no base, so it contributes nothing here.
   */
  private List<String> baseOnlyLocals(Stmt stmt) {
    Set<String> bases = new LinkedHashSet<>();
    Set<String> values = new LinkedHashSet<>();

    AbstractInvokeExpr invoke = invokeExprOf(stmt);
    if (invoke != null) {
      if (invoke instanceof AbstractInstanceInvokeExpr instance
          && instance.getBase() instanceof Local base) {
        bases.add(base.getName());
      }
      for (int i = 0; i < invoke.getArgCount(); i++) {
        if (invoke.getArg(i) instanceof Local arg) values.add(arg.getName());
      }
    }

    if (stmt instanceof JAssignStmt assign) {
      addRefBase(assign.getLeftOp(), bases);
      addRefBase(assign.getRightOp(), bases);
      if (assign.getRightOp() instanceof Local rhs) values.add(rhs.getName());
    }

    bases.removeAll(values);
    return List.copyOf(bases);
  }

  private void addRefBase(Value value, Set<String> bases) {
    if (value instanceof JInstanceFieldRef ref && ref.getBase() instanceof Local local)
      bases.add(local.getName());
    if (value instanceof JArrayRef ref && ref.getBase() instanceof Local local)
      bases.add(local.getName());
  }

  private AbstractInvokeExpr invokeExprOf(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign && assign.containsInvokeExpr())
      return assign.getInvokeExpr().orElse(null);
    if (stmt instanceof JInvokeStmt invoke) return invoke.getInvokeExpr().orElse(null);
    return null;
  }
```

`invokeExprOf` mirrors the existing `extractInvokeExpr` in the same file, which is the established
pattern here for reaching an invoke off a `Stmt`.

- [ ] **Step 5: Run the test to confirm it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgInterCfgMethodGraphBuilderTest`
Expected: PASS. Other modules will not compile yet if their `DdgNode` constructions are positional —
fix those by passing `""` and `List.of()`, which is what a hand-built test node should say.

- [ ] **Step 6: Add the static-invoke test**

```java
  @Test
  void staticInvokeHasArgumentsButNoBaseOnlyLocals() {
    MethodDdgPayload payload = payloadFor(FIXTURE, "viaStatic");

    DdgNode call = only(payload, "staticinvoke");
    assertEquals(
        List.of(), call.baseOnlyLocals(), "a staticinvoke has no receiver to exclude");
  }
```

- [ ] **Step 7: Run it**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgInterCfgMethodGraphBuilderTest`
Expected: PASS — `AbstractInstanceInvokeExpr` does not match a static invoke, so no base is added.
If this fails, the guard in Step 4 is wrong; do not "fix" it by special-casing the argument list.

- [ ] **Step 8: Add the instance-invoke and field-ref tests**

```java
  @Test
  void instanceInvokeReceiverAndFieldBaseAreBaseOnly() {
    MethodDdgPayload payload = payloadFor(FIXTURE, "viaReceiverAndField");

    DdgNode fieldRead = only(payload, "label");
    assertEquals(
        1, fieldRead.baseOnlyLocals().size(), "the field-read base is the only base-only local");
    assertFalse(
        fieldRead.baseOnlyLocals().contains(fieldRead.definedLocal()),
        "the local being defined is never its own base");
  }
```

- [ ] **Step 9: Add the receiver-and-argument test (Review Focus 3)**

```java
  @Test
  void aLocalThatIsBothReceiverAndArgumentIsNotBaseOnly() {
    MethodDdgPayload payload = payloadFor(FIXTURE, "bothRoles");

    DdgNode call = only(payload, "join");
    assertEquals(
        List.of(),
        call.baseOnlyLocals(),
        "a local passed as an argument carries value, so it is not base-only");
  }
```

- [ ] **Step 10: Run the whole module's tests**

Run: `cd java && mvn -q -pl bytecode-analysis test`
Expected: PASS, including the pre-existing `DdgInterCfgMethodGraphBuilderTest` case at line 45.

- [ ] **Step 11: Run the full suite**

Run: `bash run-all-tests.sh`
Expected: `All test suites passed.` and `Test cases: 33/33 passed`. The artifact gains two JSON keys
(`defined_local`, `base_only_locals`); nothing reads them yet, so no E2E assertion should move. If
one does, read it before changing it — it may be asserting an exact node shape.

- [ ] **Step 12: Commit**

```bash
git diff --cached --name-only
git add java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/DdgNode.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgInterCfgMethodGraphBuilderTest.java \
        test-fixtures/src/com/example/app/BaseOnlyFixture.java
git commit -m "feat(ddg): carry each statement's defined local and base-only locals from the AST

Both are computed once, in the producer that holds the Jimple AST, so no
consumer has to re-derive them or parse rendered statement text. A local used
as both receiver and argument carries value and is deliberately not listed.

Replaces this builder's two unit tests, which asserted assertTrue(true) and a
record's own getters, and cited a task that does not exist."
```

---

### Task 2: CONST_PARAM edges are terminal

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java:38-96`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgSliceBuilderTest.java`
- Create: `test-fixtures/src/com/example/app/ReceiverConflationFixture.java`
- Create: `test-fixtures/tests/test_receiver_conflation_slice.sh`
- Modify: `test-fixtures/tests/test_const_param_slice.sh:41-44`

**Interfaces:**
- Consumes: nothing from Task 1. This task is independent of it; it is sequenced second only because
  Task 3 builds on both.
- Produces: no new API. Behaviour change — a slice no longer contains nodes upstream of a constant
  argument's call site.

- [ ] **Step 1: Write the failing test**

Follow the existing `DdgSliceBuilderTest` helper style (`node(...)`, `callNode(...)`,
`localEdge(...)` at lines 16-79). Note the helpers pass `null` for the operand maps; add `""` and
`List.of()` for the two new components from Task 1.

```java
  @Test
  void aConstantArgumentEndsTheWalkAtItsCallSite() {
    String caller = "<com.example.Caller: void run()>";
    String callee = "<com.example.Callee: void take(java.lang.String)>";

    DdgNode callSite = callNode(caller, "s1", "specialinvoke this.take(\"PGM001\")", callee);
    DdgNode earlier = node(caller, "s0", "this := @this: com.example.Caller", StmtKind.IDENTITY);
    DdgNode param = node(callee, "p0", "name := @parameter0: java.lang.String", StmtKind.IDENTITY);

    Artifact artifact =
        artifact(
            List.of(),
            List.of(),
            List.of(callSite, earlier, param),
            List.of(
                new DdgEdge(callSite.id(), param.id(), new ConstParamEdge("\"PGM001\"")),
                localEdge(caller, "s0", caller, "s1")));

    DdgSlice slice = new DdgSliceBuilder().build(artifact, callee, "name");

    assertTrue(
        slice.nodes().stream().anyMatch(n -> n.localVar().equals("\"PGM001\"")),
        "the literal is reported against the call site that wrote it");
    assertFalse(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s0")),
        "nothing upstream of the call site is in the slice");
  }
```

- [ ] **Step 2: Run it to confirm it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest#aConstantArgumentEndsTheWalkAtItsCallSite`
Expected: FAIL on the second assertion — `s0` is currently pulled in, because the call-site node is
enqueued and expanded.

- [ ] **Step 3: Make the CONST_PARAM branch terminal**

In `build(...)`, declare a collector before the loop:

```java
    // nodeId -> the literal that reached it. Recorded for provenance, never expanded: once the
    // traced value IS a literal, nothing upstream can influence it. Deliberately NOT added to
    // `visited`, so a node reachable by some other edge still expands when reached that way.
    Map<String, String> terminals = new LinkedHashMap<>();
```

Replace the `ConstParamEdge` arm of the `for (DdgEdge edge : incoming)` loop with:

```java
        if (edge.edgeInfo() instanceof ConstParamEdge cpe) {
          resultEdges.add(
              buildEdge(
                  edge.from(), fromNode.method(), item.nodeId(), ddgNode.method(), edge.edgeInfo()));
          terminals.put(edge.from(), cpe.value());
          continue;
        }
```

and delete the old `else if (edge.edgeInfo() instanceof ConstParamEdge cpe)` branch that set
`fromLocal`. After the `while` loop, before building the result:

```java
    terminals.forEach(
        (nodeId, literal) -> {
          if (visited.contains(nodeId)) return;
          DdgNode node = nodeIndex.get(nodeId);
          if (node != null) resultNodes.add(buildResultNode(node, literal, null));
        });
```

- [ ] **Step 4: Run the test to confirm it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest`
Expected: PASS, all cases in the class.

- [ ] **Step 5: Write the "reachable by another route" test (Review Focus 4)**

```java
  @Test
  void aConstantCallSiteReachableAnotherWayStillExpands() {
    String caller = "<com.example.Caller: void run()>";
    String callee = "<com.example.Callee: void take(java.lang.String)>";

    DdgNode callSite = callNode(caller, "s1", "specialinvoke this.take(\"PGM001\")", callee);
    DdgNode earlier = node(caller, "s0", "this := @this: com.example.Caller", StmtKind.IDENTITY);
    DdgNode param = node(callee, "p0", "name := @parameter0: java.lang.String", StmtKind.IDENTITY);
    DdgNode later = node(caller, "s2", "$r = this", StmtKind.ASSIGN);

    Artifact artifact =
        artifact(
            List.of(),
            List.of(),
            List.of(callSite, earlier, param, later),
            List.of(
                new DdgEdge(callSite.id(), param.id(), new ConstParamEdge("\"PGM001\"")),
                localEdge(caller, "s0", caller, "s1"),
                localEdge(caller, "s1", caller, "s2")));

    // Seeding on `later` reaches the call site through a LOCAL edge, not the CONST_PARAM edge.
    DdgSlice slice = new DdgSliceBuilder().build(artifact, caller, "$r");

    assertTrue(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s0")),
        "reached by a LOCAL edge, the call site expands normally");
  }
```

- [ ] **Step 6: Run it**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest`
Expected: PASS. If it fails, the implementation marked the *node* finished rather than the *edge*
terminal — re-read Step 3's comment.

- [ ] **Step 7: Add the receiver-conflation fixture**

Create `test-fixtures/src/com/example/app/ReceiverConflationFixture.java` exactly as below. `load`
must assign the call's result: the RETURN edge into an ASSIGN_INVOKE node is what let the old walk
re-descend into `getData`'s body.

```java
package com.example.app;

/**
 * A passthrough argument travelling down a delegate chain, alongside a receiver built by an
 * unrelated lookup that carries a string constant of its own.
 *
 * <p>Slicing {@code pgm} must yield {@code "PGM001"} and nothing else.
 * {@code "ejb/example/service/RemoteHome"} belongs to the receiver {@code remote}, two frames away.
 */
public class ReceiverConflationFixture {

  public String load(String input) {
    Delegate d = new Delegate();
    return d.getData("PGM001", input);
  }
}

class Delegate {

  String getData(String programName, String input) {
    Remote remote = getRemoteBean();
    return remote.fetch(programName, input);
  }

  Remote getRemoteBean() {
    return ServiceLocator.getInstance().create("ejb/example/service/RemoteHome");
  }
}

class Remote {

  String fetch(String programName, String input) {
    return dao(programName, input);
  }

  String dao(String pgm, String in) {
    return pgm + ":" + in;
  }
}

class ServiceLocator {

  private static final ServiceLocator INSTANCE = new ServiceLocator();

  static ServiceLocator getInstance() {
    return INSTANCE;
  }

  Remote create(String jndiName) {
    return jndiName.isEmpty() ? null : new Remote();
  }
}
```

- [ ] **Step 8: Write the E2E test**

Create `test-fixtures/tests/test_receiver_conflation_slice.sh`. Assert the constant set by
**equality**, and print the population beside every count — a bare `0` is a claim, not a result.

```bash
#!/usr/bin/env bash
# E2E: slicing a passthrough argument must not report constants belonging to an unrelated
# receiver's construction chain. Before CONST_PARAM became terminal this slice reported both
# "PGM001" and the receiver's JNDI lookup name, with nothing to tell them apart.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

DAO="<com.example.app.Remote: java.lang.String dao(java.lang.String,java.lang.String)>"

echo "receiver-conflation slice"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.ReceiverConflationFixture#load \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/rc-ddg.json"

# Both constants exist in the DDG: the test is that only one reaches the slice.
assert_json_contains "$OUT/rc-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | sort
   == ["\"PGM001\"", "\"ejb/example/service/RemoteHome\""]' \
  "the DDG carries both constants, so the slice has something to get wrong"

$B ddg-slice --input "$OUT/rc-ddg.json" --method "$DAO" --local-var "pgm" \
  2>/dev/null > "$OUT/rc-slice.json"

CONSTS=$(jq -r '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value]
  | unique | join(", ")' "$OUT/rc-slice.json")
NODES=$(jq '.nodes | length' "$OUT/rc-slice.json")

assert_json_contains "$OUT/rc-slice.json" \
  '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | unique
   == ["\"PGM001\""]' \
  "slicing dao(pgm) reports exactly one constant [$CONSTS] over $NODES nodes"

assert_json_contains "$OUT/rc-slice.json" \
  '[.nodes[] | select(.method | test("ServiceLocator"))] | length == 0' \
  "no ServiceLocator node is in the slice ($NODES nodes checked)"

report
```

- [ ] **Step 9: Compile the fixture and run only this E2E case**

Run:
```bash
javac --release 21 -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
bash test-fixtures/tests/test_receiver_conflation_slice.sh
```
Expected: all four assertions PASS.

- [ ] **Step 10: Prove the E2E gate can fail**

A constants-equality assertion that cannot fail is not a gate. Verify it against the pre-change
behaviour:

```bash
git stash push java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java
cd java && mvn -q package -DskipTests && cd ..
bash test-fixtures/tests/test_receiver_conflation_slice.sh   # MUST fail
git stash pop
cd java && mvn -q package -DskipTests && cd ..
bash test-fixtures/tests/test_receiver_conflation_slice.sh   # MUST pass
```
Expected: the first run reports the constants assertion failing with both values listed. If it
passes, the assertion is not testing what it claims — fix it before continuing.

- [ ] **Step 11: Invert the comment that documents the bug**

`test_const_param_slice.sh:41-44` currently reads "Containment, not equality: the slice walker
follows every incoming edge of each node it visits, whatever local that edge carries, so arriving at
middle()'s call site brings len's constant along with name's. Over-approximate in the same way PARAM
and HEAP edges already are; the consumer picks its parameter by looking at the edge's target."

That comment asserts the bug. Replace it and tighten the assertion below it:

```bash
# The slice stops at the call site that wrote the literal, so only name's constant is reported.
# len's 1300 still appears in that call site's `stmt` text, which names every argument -- the
# per-parameter answer is the CONST_PARAM edge value, matched by argument index, not the text.
assert_json_contains "$OUT/const-param-slice.json" \
  '[.edges[] | select(.edge_info.kind == "CONST_PARAM") | .edge_info.value] | unique
   == ["\"PGM0001\""]' \
  "slice from sink.name reports only name's literal"
```

- [ ] **Step 12: Run the full suite**

Run: `bash run-all-tests.sh`
Expected: `All test suites passed.`, `Test cases: 34/34 passed` — 33 before plus the new case.

- [ ] **Step 13: Commit**

```bash
git diff --cached --name-only
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgSliceBuilderTest.java \
        test-fixtures/src/com/example/app/ReceiverConflationFixture.java \
        test-fixtures/tests/test_receiver_conflation_slice.sh \
        test-fixtures/tests/test_const_param_slice.sh
git commit -m "fix(ddg-slice): stop the walk at a constant argument's call site

The CONST_PARAM branch set the tracked local to the literal and then expanded
that call site anyway, despite its comment saying the flow stops there. Its
RETURN edge descended back into the callee and swept in every sibling
argument and receiver chain below -- 22 of the 26 nodes in the new fixture.

The call-site node is still reported, so the constant keeps its provenance.
The edge is marked terminal rather than the node finished, so a node
reachable by another route still expands.

The constant-parameter test's containment assertion documented this
over-approximation as intended; it asserted the bug and is now an equality."
```

---

### Task 3: Value-flow slicing excludes base-only locals

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java:72-92`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgSliceBuilderTest.java`
- Create: `test-fixtures/src/com/example/app/HeapReceiverFixture.java`
- Modify: `test-fixtures/tests/test_receiver_conflation_slice.sh`

**Interfaces:**
- Consumes: `DdgNode.baseOnlyLocals()` and `DdgNode.definedLocal()` from Task 1; the terminal
  CONST_PARAM behaviour from Task 2.
- Produces: no new API. There is **no flag** — receiver chains are never included. Restoring the old
  behaviour would be deleting the one `continue` added here.

- [ ] **Step 1: Write the failing test**

```java
  @Test
  void aLocalUsedOnlyAsAnInvokeReceiverIsNotFollowed() {
    String m = "<com.example.Foo: java.lang.String run()>";

    // $r = virtualinvoke recv.call(arg)  -- recv is base-only, arg carries value
    DdgNode call = nodeWithLocals(m, "s2", "$r = virtualinvoke recv.call(arg)",
        StmtKind.ASSIGN_INVOKE, "$r", List.of("recv"));
    DdgNode recvDef = nodeWithLocals(m, "s0", "recv = new com.example.Bar",
        StmtKind.ASSIGN, "recv", List.of());
    DdgNode argDef = nodeWithLocals(m, "s1", "arg := @parameter0: java.lang.String",
        StmtKind.IDENTITY, "arg", List.of());

    Artifact artifact =
        artifact(
            List.of(),
            List.of(),
            List.of(call, recvDef, argDef),
            List.of(localEdge(m, "s0", m, "s2"), localEdge(m, "s1", m, "s2")));

    DdgSlice slice = new DdgSliceBuilder().build(artifact, m, "$r");

    assertTrue(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s1")),
        "the argument's definition is value flow and is followed");
    assertFalse(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s0")),
        "the receiver's definition is identity, not value, and is not followed");
  }
```

Add the helper this needs beside the existing ones:

```java
  private static DdgNode nodeWithLocals(
      String methodSig, String localId, String stmt, StmtKind kind,
      String definedLocal, List<String> baseOnlyLocals) {
    return new DdgNode(
        methodSig + "#" + localId, methodSig, localId, stmt, -1, kind,
        Map.of(), null, null, null, null, definedLocal, baseOnlyLocals);
  }
```

- [ ] **Step 2: Run it to confirm it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest#aLocalUsedOnlyAsAnInvokeReceiverIsNotFollowed`
Expected: FAIL on the second assertion — `s0` is currently followed.

- [ ] **Step 3: Skip LOCAL edges that feed only a base**

Inside the `for (DdgEdge edge : incoming)` loop in `build(...)`, immediately after
`if (fromNode == null) continue;`:

```java
        // A local used solely as a base or receiver carries identity, not value. `$r` does depend
        // on which object `recv` is, so this edge is correct dataflow -- it is simply not an answer
        // to "what value reached this argument", which is the question a slice is asked.
        if (edge.edgeInfo() instanceof LocalEdge
            && ddgNode.baseOnlyLocals().contains(fromNode.definedLocal())) {
          continue;
        }
```

Only `LocalEdge` is filtered. `HeapEdge` is the write that produced the value, `ParamEdge` and
`ReturnEdge` cross call boundaries, `ConstParamEdge` is already terminal — none of them are
receiver flow.

- [ ] **Step 4: Run the test to confirm it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest`
Expected: PASS, whole class.

- [ ] **Step 5: Add the receiver-and-argument test (Review Focus 3, consumer side)**

```java
  @Test
  void aLocalThatIsAlsoAnArgumentIsStillFollowed() {
    String m = "<com.example.Foo: java.lang.String run()>";

    // $r = virtualinvoke j.join(j) -- Task 1 leaves baseOnlyLocals empty for this shape
    DdgNode call = nodeWithLocals(m, "s1", "$r = virtualinvoke j.join(j)",
        StmtKind.ASSIGN_INVOKE, "$r", List.of());
    DdgNode jDef = nodeWithLocals(m, "s0", "j = new com.example.Joiner",
        StmtKind.ASSIGN, "j", List.of());

    Artifact artifact =
        artifact(List.of(), List.of(), List.of(call, jDef), List.of(localEdge(m, "s0", m, "s1")));

    DdgSlice slice = new DdgSliceBuilder().build(artifact, m, "$r");

    assertTrue(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s0")),
        "a local passed as an argument carries value and is followed");
  }
```

- [ ] **Step 6: Add the field-read base test**

```java
  @Test
  void aLocalUsedOnlyAsAFieldReadBaseIsNotFollowed() {
    String m = "<com.example.Foo: java.lang.String read()>";

    DdgNode fieldRead = nodeWithLocals(m, "s1", "$v = h.<com.example.Holder: java.lang.String f>",
        StmtKind.ASSIGN, "$v", List.of("h"));
    DdgNode holderDef = nodeWithLocals(m, "s0", "h = virtualinvoke this.holder()",
        StmtKind.ASSIGN_INVOKE, "h", List.of());

    Artifact artifact =
        artifact(
            List.of(), List.of(), List.of(fieldRead, holderDef),
            List.of(localEdge(m, "s0", m, "s1")));

    DdgSlice slice = new DdgSliceBuilder().build(artifact, m, "$v");

    assertFalse(
        slice.nodes().stream().anyMatch(n -> n.stmtId().equals("s0")),
        "which object was read from is identity, not the value read");
  }
```

- [ ] **Step 7: Run both new tests**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgSliceBuilderTest`
Expected: PASS.

- [ ] **Step 8: Add the heap fixture**

Create `test-fixtures/src/com/example/app/HeapReceiverFixture.java`:

```java
package com.example.app;

/**
 * A field write whose receiver is built by an unrelated lookup carrying its own constant.
 *
 * <p>Slicing {@code pgm} must not report {@code "jndi/unrelated/HolderHome"}. Unlike the delegate
 * case this leak does not travel through a CONST_PARAM edge, so making constants terminal does not
 * remove it -- the field read genuinely depends on which object it read from, and only excluding
 * base-only locals separates that from the value.
 */
public class HeapReceiverFixture {

  public String run(String input) {
    write(input);
    return read();
  }

  void write(String input) {
    holder().pgm = input.trim();
  }

  String read() {
    return sink(holder().pgm);
  }

  String sink(String pgm) {
    return pgm + "!";
  }

  Holder holder() {
    return Registry.lookup("jndi/unrelated/HolderHome");
  }
}

class Holder {
  String pgm;
}

class Registry {
  static Holder lookup(String name) {
    return name.isEmpty() ? null : new Holder();
  }
}
```

- [ ] **Step 9: Extend the E2E with the heap case**

Append to `test-fixtures/tests/test_receiver_conflation_slice.sh`, before `report`. HEAP edges are
opt-in behind `--unbounded`; without it this case proves nothing.

```bash
echo ""
echo "heap-receiver slice"

SINK="<com.example.app.HeapReceiverFixture: java.lang.String sink(java.lang.String)>"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.HeapReceiverFixture#run \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg --unbounded 2>/dev/null > "$OUT/hr-ddg.json"

assert_json_contains "$OUT/hr-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "HEAP")] | length == 1' \
  "the field write/read pair produced a HEAP edge, so the slice can cross it"

$B ddg-slice --input "$OUT/hr-ddg.json" --method "$SINK" --local-var "pgm" \
  2>/dev/null > "$OUT/hr-slice.json"

HR_NODES=$(jq '.nodes | length' "$OUT/hr-slice.json")

assert_json_contains "$OUT/hr-slice.json" \
  '[.nodes[] | select(.stmt | test("jndi/unrelated/HolderHome"))] | length == 0' \
  "the receiver's JNDI constant is absent from the slice ($HR_NODES nodes checked)"

assert_json_contains "$OUT/hr-slice.json" \
  '[.edges[].edge_info.kind] | contains(["HEAP"])' \
  "the slice still crosses the HEAP edge to the write ($HR_NODES nodes)"
```

- [ ] **Step 10: Run the E2E case**

Run:
```bash
javac --release 21 -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
bash test-fixtures/tests/test_receiver_conflation_slice.sh
```
Expected: every assertion PASS, including both the delegate and heap sections.

- [ ] **Step 11: Prove the heap gate can fail**

```bash
git stash push java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java
cd java && mvn -q package -DskipTests && cd ..
bash test-fixtures/tests/test_receiver_conflation_slice.sh   # the JNDI assertion MUST fail
git stash pop
cd java && mvn -q package -DskipTests && cd ..
```
Expected: the stashed run reports the JNDI-absence assertion failing. Task 2's change alone does not
fix this case — if the assertion passes with only Task 2 applied, the fixture is not reproducing the
heap shape and must be corrected before continuing.

- [ ] **Step 12: Confirm `--resolve-receiver-types` still resolves**

This is the one feature that structurally depends on tracing a receiver. It seeds its own walk on
the receiver local, which makes the receiver the tracked value rather than a base, so exclusion must
not touch it.

Run: `bash test-fixtures/tests/test_inter_proc_iface_dispatch.sh`
Expected: PASS. If it fails, the filter is matching on the seed's own node — the exclusion must
compare the *source* node's `definedLocal` against the *current* node's `baseOnlyLocals`, never the
other way round.

- [ ] **Step 13: Run the full suite**

Run: `bash run-all-tests.sh`
Expected: `All test suites passed.`, `Test cases: 34/34 passed`.

- [ ] **Step 14: Commit**

```bash
git diff --cached --name-only
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgSliceBuilderTest.java \
        test-fixtures/src/com/example/app/HeapReceiverFixture.java \
        test-fixtures/tests/test_receiver_conflation_slice.sh
git commit -m "fix(ddg-slice): a slice follows value flow, not receiver identity

A local used solely as a base or receiver is skipped when walking LOCAL
edges. Following it is correct backward dataflow -- the value read does
depend on which object produced it -- but it does not answer the question a
slice is asked, and it is what dragged an unrelated lookup's constant into a
traced argument's slice.

No flag. The feature that depends on tracing a receiver,
--resolve-receiver-types, seeds its walk on the receiver local, which makes
it the tracked value rather than a base, so it is unaffected and still
reaches its allocation site."
```

---

## Follow-on plan

The spec's remaining four units — replacing the 35 statement-text-parsing sites with AST-derived
typed operands, including the `extractArgLocal` comma defect that truncates one constant and drops
the next — are a separate deliverable and get their own plan. **That defect is actively wrong and
silently lossy today**, independent of slicing, so it may deserve to go first; the sequencing is a
judgement call for the reviewer of this plan.

Nothing in this plan depends on those units: Tasks 1-3 add AST-derived fields and read them, without
touching the existing text parsing.
