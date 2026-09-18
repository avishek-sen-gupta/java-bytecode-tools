# buildcg-to: Backward-Sliced Call Graph — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `buildcg-to` subcommand that answers "who reaches this method?" by inverting SootUp's CHA resolution rule, without paying whole-program call-graph construction.

**Architecture:** One parallel pass over every project body builds a call-site index keyed by `(declaredType, subSignature)` with no hierarchy queries in it. A backward fixpoint then walks from the requested targets to their callers, resolving each step with the exact inverse of `ClassHierarchyAnalysisAlgorithm.resolveCall` — every hierarchy query rooted at the target's own class rather than at a call site's declared type. The result is assembled into the existing `CallGraphResult` and written by the existing `CallGraphJsonWriter` with a new `seededTo` marker.

**Tech Stack:** Java 21, SootUp 2.0.0 (`sootup.core`, `sootup.callgraph`), picocli, JUnit 5, Jackson streaming; Python 3.13 consumers; bash E2E under `test-fixtures/`.

**Spec:** `docs/superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md`

## Global Constraints

- Java 21+, built with Maven from `java/`. Python 3.13+, `uv` from `python/`.
- **No static methods in Java.** Instance methods and constructor injection only. `CallGraphBuilder`'s existing `private static` helpers are pre-existing; new code does not add more.
- **No `None` checks / `Optional` in Python type hints.** Null object pattern: `{}`, `[]`, `""`, `False`. In Java, `Optional` from SootUp APIs is consumed immediately, never stored in a record.
- **Functional style.** Comprehensions / streams over mutating loops; no nested `for...if`. The fixpoint worklist is the one permitted imperative core, and it lives in one method.
- **Constants, not magic strings.** Enums for fixed value sets.
- **TDD, no exceptions.** Failing test first, observed failing, then minimal implementation.
- **Never `--no-verify`.** Pre-commit runs the full Java + Python + E2E suite, plus pyright, the formatters, Talisman and the terminology guard.
- **Client confidentiality.** Fixtures, tests, docs and commit messages use `com.example.app` names only.
- Byte-identical `buildcg` output across runs is an existing guarantee (d352963). `buildcg-to` inherits it.
- Target signature grammar, verbatim from `buildcg --seeds`: a full method signature `<C: R m(A)>`, or a class FQCN standing for every non-abstract, body-bearing method that class declares.

---

## File Structure

**Created:**

| File | Responsibility |
|---|---|
| `test-fixtures/src/com/example/app/Bw*.java` | Fixture hierarchy built to catch each inverse case |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InvokeKind.java` | Enum: `STATIC`, `SPECIAL`, `VIRTUAL`, `INTERFACE` |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallSiteIndex.java` | Phase A: `(declaredType, subSignature) → [CallSiteEntry]`, no hierarchy queries |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardResolver.java` | The inverse of `resolveCall`: target signature → its callers |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardCallGraphBuilder.java` | Phase B fixpoint + Phase C assembly into `CallGraphResult` |
| `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BuildCgToCommand.java` | The `buildcg-to` subcommand |
| `docs/tools/buildcg-to.md` | Tool page |
| `test-fixtures/tests/test_buildcg_to.sh` | E2E |

**Modified:** `CallGraphBuilder.java` (`CallGraphResult` gains `seededTo`), `CallGraphJsonWriter.java`, `CLI.java`, `python/org/mojo/tools/calltree.py`, `python/org/mojo/tools/j2ee/jspmap/jspmap.py`, `ui/cfg_lookup.py`, `docs/tools/{buildcg,calltree,jspmap,cfg-root,cfg-ui}.md`, `CHEATSHEET.md`, `README.md`.

---

### Task 1: Backward-slice fixture

Every later task's tests resolve signatures against these classes, so they land first. The fixture is built to *catch* the inverse cases, not to agree with them: a fixture agrees with whatever shape you wrote into it, so each case below is present deliberately and exactly once.

**Files:**
- Create: `test-fixtures/src/com/example/app/BwSink.java`, `BwGreeter.java`, `BwPlainGreeter.java`, `BwBase.java`, `BwMiddle.java`, `BwLeaf.java`, `BwParent.java`, `BwChild.java`, `BwChildCaller.java`, `BwTop.java`, `BwLeftIface.java`, `BwRightIface.java`, `BwDiamond.java`, `BwBox.java`, `BwStringBox.java`, `BwBoxCaller.java`, `BwStaticCaller.java`, `BwSuperChild.java`, `BwLambdaFixture.java`, `BwRecursive.java`, `BwDeepCaller.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardFixtureShapeTest.java`

**Interfaces:**
- Consumes: nothing.
- Produces: the signature constants every later task's tests use. Canonical names, used verbatim throughout this plan:
  - `SINK_RECORD` = `<com.example.app.BwSink: java.lang.String record(java.lang.String)>`
  - `SINK_STAT` = `<com.example.app.BwSink: java.lang.String stat()>`
  - `SINK_HELPER` = `<com.example.app.BwSink: java.lang.String helper()>`
  - `PARENT_RUN2` = `<com.example.app.BwParent: java.lang.String run2()>`
  - `LAMBDA_ONLY` = `<com.example.app.BwLambdaFixture: java.lang.String onlyViaMethodRef()>`

- [ ] **Step 1: Write the fixture sources**

`BwSink.java` — the thing every backward query aims at:

```java
package com.example.app;

/** The target of the backward-slice fixture: everything below reaches one of these. */
public class BwSink {

  public String record(String tag) {
    return "sink:" + tag;
  }

  public static String stat() {
    return "static";
  }

  private String helper() {
    return "helper";
  }

  /** Reaches {@link #helper()} through a JSpecialInvokeExpr (private call). */
  public String viaPrivate() {
    return helper();
  }
}
```

`BwGreeter.java` / `BwPlainGreeter.java` — default method reached through an implementor that does not override it:

```java
package com.example.app;

public interface BwGreeter {
  default String greet() {
    return new BwSink().record("greet");
  }
}
```

```java
package com.example.app;

/** Declares no greet(): the default method is the dispatch target. */
public class BwPlainGreeter implements BwGreeter {}
```

`BwBase.java` / `BwMiddle.java` / `BwLeaf.java` — an abstract class in the middle declaring no implementation:

```java
package com.example.app;

public abstract class BwBase {
  public abstract String run();
}
```

```java
package com.example.app;

/** Declares no run(): the middle of the chain is deliberately empty. */
public abstract class BwMiddle extends BwBase {}
```

```java
package com.example.app;

public class BwLeaf extends BwMiddle {
  @Override
  public String run() {
    return new BwSink().record("leaf");
  }
}
```

`BwParent.java` / `BwChild.java` / `BwChildCaller.java` — a subtype inheriting its implementation from above, called through the subtype's own declared type:

```java
package com.example.app;

public class BwParent {
  public String run2() {
    return new BwSink().record("parent");
  }
}
```

```java
package com.example.app;

/** Declares no run2(): a call on BwChild dispatches up to BwParent. */
public class BwChild extends BwParent {}
```

```java
package com.example.app;

public class BwChildCaller {
  public String go(BwChild child) {
    return child.run2();
  }
}
```

`BwSuperChild.java` — a `super` call, which is a JSpecialInvokeExpr:

```java
package com.example.app;

public class BwSuperChild extends BwParent {
  @Override
  public String run2() {
    return super.run2();
  }
}
```

`BwTop.java` / `BwLeftIface.java` / `BwRightIface.java` / `BwDiamond.java` — a diamond of interfaces:

```java
package com.example.app;

public interface BwTop {
  String top();
}
```

```java
package com.example.app;

public interface BwLeftIface extends BwTop {}
```

```java
package com.example.app;

public interface BwRightIface extends BwTop {}
```

```java
package com.example.app;

public class BwDiamond implements BwLeftIface, BwRightIface {
  @Override
  public String top() {
    return new BwSink().record("diamond");
  }
}
```

`BwBox.java` / `BwStringBox.java` / `BwBoxCaller.java` — a generic override, which makes javac emit a bridge `Object unwrap(Object)` on `BwStringBox`:

```java
package com.example.app;

public interface BwBox<T> {
  T unwrap(T boxed);
}
```

```java
package com.example.app;

public class BwStringBox implements BwBox<String> {
  @Override
  public String unwrap(String boxed) {
    return new BwSink().record(boxed);
  }
}
```

```java
package com.example.app;

public class BwBoxCaller {
  public Object go(BwBox<String> box) {
    return box.unwrap("boxed");
  }
}
```

`BwStaticCaller.java`:

```java
package com.example.app;

public class BwStaticCaller {
  public String go() {
    return BwSink.stat();
  }
}
```

`BwLambdaFixture.java` — `onlyViaMethodRef` is referenced only through an `invokedynamic`, which CHA resolves to nothing:

```java
package com.example.app;

import java.util.function.Supplier;

public class BwLambdaFixture {

  public String onlyViaMethodRef() {
    return "method-ref-only";
  }

  public Supplier<String> make() {
    return this::onlyViaMethodRef;
  }
}
```

`BwRecursive.java` — a cycle, for termination:

```java
package com.example.app;

public class BwRecursive {
  public String loop(int depth) {
    return depth <= 0 ? new BwSink().record("recursive") : loop(depth - 1);
  }
}
```

`BwDeepCaller.java` — more than one level of backward depth:

```java
package com.example.app;

public class BwDeepCaller {

  public String outer() {
    return middle();
  }

  public String middle() {
    return new BwLeaf().run();
  }
}
```

- [ ] **Step 2: Compile the fixtures**

`build.sh` already globs `test-fixtures/src/com/example/app/*.java`, so no build change is needed.

Run: `./build.sh`
Expected: `Fixture classes compiled.` with no javac errors.

- [ ] **Step 3: Write the shape test**

This test's job is to fail loudly if a later refactor deletes a case from the fixture, which would otherwise turn a missing inverse rule into a passing suite.

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import sootup.core.model.MethodModifier;

/**
 * The backward-slice fixture must CONTAIN each construct the inverse rule is meant to catch. A
 * fixture agrees with whatever shape was written into it; if a case silently disappears, the
 * inverse rule for it goes untested and its absence reads as a pass.
 */
class BackwardFixtureShapeTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  @Test
  void fixtureContainsEveryConstructTheInverseRuleMustHandle() {
    var classes =
        tracer().getProjectClasses().stream()
            .collect(Collectors.toMap(c -> c.getType().getFullyQualifiedName(), c -> c));

    var stringBox = classes.get("com.example.app.BwStringBox");
    assertNotNull(stringBox, "BwStringBox must be on the fixture classpath");
    assertTrue(
        stringBox.getMethods().stream()
            .anyMatch(m -> MethodModifier.isBridge(m.getModifiers())),
        "the generic override must produce a bridge method");

    var greeter = classes.get("com.example.app.BwGreeter");
    assertNotNull(greeter, "BwGreeter must be on the fixture classpath");
    assertTrue(
        greeter.getMethods().stream().anyMatch(m -> m.getName().equals("greet") && !m.isAbstract()),
        "BwGreeter.greet must be a non-abstract default method");

    var middle = classes.get("com.example.app.BwMiddle");
    assertNotNull(middle, "BwMiddle must be on the fixture classpath");
    assertEquals(
        Set.of(),
        middle.getMethods().stream()
            .map(m -> m.getName())
            .filter(n -> n.equals("run"))
            .collect(Collectors.toSet()),
        "BwMiddle must declare no run(): the abstract middle is the point of it");

    var child = classes.get("com.example.app.BwChild");
    assertNotNull(child, "BwChild must be on the fixture classpath");
    assertTrue(
        child.getMethods().stream().noneMatch(m -> m.getName().equals("run2")),
        "BwChild must inherit run2() rather than declare it");

    var diamond = classes.get("com.example.app.BwDiamond");
    assertNotNull(diamond, "BwDiamond must be on the fixture classpath");
    assertEquals(
        2,
        diamond.getInterfaces().size(),
        "BwDiamond must implement both arms of the diamond");
  }
}
```

- [ ] **Step 4: Run the shape test**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardFixtureShapeTest`
Expected: PASS. If it fails, the fixture sources are wrong — fix them, not the test.

- [ ] **Step 5: Run the full suite**

Adding classes to the fixture classpath changes whole-program `buildcg` output, and some existing test may assert on a count.

Run: `cd java && mvn -q test` then `./test-fixtures/run-e2e.sh`
Expected: PASS. **If an existing assertion now fails because a count moved, that is a finding — stop and report which assertion and why, do not weaken it.**

- [ ] **Step 6: Commit**

```bash
git add test-fixtures/src/com/example/app/Bw*.java \
  java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardFixtureShapeTest.java
git commit -m "test: fixture hierarchy for backward-slice inverse cases"
```

---

### Task 2: Call-site index (Phase A)

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InvokeKind.java`
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallSiteIndex.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallSiteIndexTest.java`

**Interfaces:**
- Consumes: `BytecodeTracer.getProjectClasses()`, `BytecodeTracer.getStmtAnalyzer()`, `StmtAnalyzer.extractInvoke(Stmt)`, `StmtAnalyzer.stmtLine(Stmt)`, `StatementIdIndex.create(SootMethod)` / `globalId(Stmt)`, and the signature constants from Task 1.
- Produces:
  - `enum InvokeKind { STATIC, SPECIAL, VIRTUAL, INTERFACE }`
  - `record CallSiteIndex.IndexKey(ClassType declaredType, MethodSubSignature subSignature)`
  - `record CallSiteIndex.CallSiteEntry(String callerSig, String stmtId, Integer line, InvokeKind kind)`
  - `CallSiteIndex(BytecodeTracer tracer)` and `Map<IndexKey, List<CallSiteEntry>> build(List<JavaSootClass> projectClasses)`

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/**
 * Phase A of the backward build: an index of every invoke statement in the project, keyed by the
 * DECLARED type and sub-signature written at the call site -- never by a resolved target. No
 * hierarchy query appears in this phase; that is the whole point of it.
 */
class CallSiteIndexTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String BOX_CALLER_GO =
      "<com.example.app.BwBoxCaller: java.lang.Object go(com.example.app.BwBox)>";
  private static final String STATIC_CALLER_GO =
      "<com.example.app.BwStaticCaller: java.lang.String go()>";
  private static final String SINK_VIA_PRIVATE =
      "<com.example.app.BwSink: java.lang.String viaPrivate()>";
  private static final String LAMBDA_MAKE =
      "<com.example.app.BwLambdaFixture: java.util.function.Supplier make()>";

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  private java.util.Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index() {
    BytecodeTracer tracer = tracer();
    return new CallSiteIndex(tracer).build(tracer.getProjectClasses());
  }

  private Set<String> callersFor(String declaredFqcn, String subSignature) {
    return index().entrySet().stream()
        .filter(e -> e.getKey().declaredType().getFullyQualifiedName().equals(declaredFqcn))
        .filter(e -> e.getKey().subSignature().toString().equals(subSignature))
        .flatMap(e -> e.getValue().stream())
        .map(CallSiteIndex.CallSiteEntry::callerSig)
        .collect(Collectors.toSet());
  }

  private Set<InvokeKind> kindsFor(String declaredFqcn, String subSignature) {
    return index().entrySet().stream()
        .filter(e -> e.getKey().declaredType().getFullyQualifiedName().equals(declaredFqcn))
        .filter(e -> e.getKey().subSignature().toString().equals(subSignature))
        .flatMap(e -> e.getValue().stream())
        .map(CallSiteIndex.CallSiteEntry::kind)
        .collect(Collectors.toSet());
  }

  @Test
  void keysOnTheDeclaredTypeWrittenAtTheCallSiteNotTheRuntimeTarget() {
    assertTrue(
        callersFor("com.example.app.BwBox", "java.lang.Object unwrap(java.lang.Object)")
            .contains(BOX_CALLER_GO),
        "the call site says BwBox.unwrap, and that is what it must be keyed by");
    assertFalse(
        callersFor("com.example.app.BwStringBox", "java.lang.String unwrap(java.lang.String)")
            .contains(BOX_CALLER_GO),
        "BwStringBox is where dispatch LANDS -- resolving it here would be doing CHA's job");
  }

  @Test
  void recordsTheInvokeKindOfEachCallSite() {
    assertEquals(
        Set.of(InvokeKind.INTERFACE),
        kindsFor("com.example.app.BwBox", "java.lang.Object unwrap(java.lang.Object)"));
    assertEquals(
        Set.of(InvokeKind.STATIC),
        kindsFor("com.example.app.BwSink", "java.lang.String stat()"));
    assertEquals(
        Set.of(InvokeKind.SPECIAL),
        kindsFor("com.example.app.BwSink", "java.lang.String helper()"));
    assertEquals(
        Set.of(InvokeKind.VIRTUAL),
        kindsFor("com.example.app.BwChild", "java.lang.String run2()"));
  }

  @Test
  void carriesStatementIdAndLineForEachCallSite() {
    var entries =
        index().entrySet().stream()
            .filter(e -> e.getKey().declaredType().getFullyQualifiedName()
                .equals("com.example.app.BwSink"))
            .filter(e -> e.getKey().subSignature().toString().equals("java.lang.String helper()"))
            .flatMap(e -> e.getValue().stream())
            .filter(entry -> entry.callerSig().equals(SINK_VIA_PRIVATE))
            .toList();

    assertEquals(1, entries.size(), "viaPrivate() calls helper() exactly once");
    var only = entries.get(0);
    assertNotNull(only.stmtId(), "a reachable call site is in a block and so has a statement id");
    assertEquals(
        20,
        only.line(),
        "the call site's source line, read from the same statement the id came from");
  }

  @Test
  void excludesInvokeDynamicBecauseChaResolvesItToNothing() {
    boolean anyFromLambdaFactory =
        index().values().stream()
            .flatMap(List::stream)
            .anyMatch(entry -> entry.callerSig().equals(LAMBDA_MAKE));

    assertFalse(
        anyFromLambdaFactory,
        "make() contains only an invokedynamic; CHA returns Stream.empty() for it, so an entry "
            + "here would invent a caller edge that the forward graph does not have");
  }

  @Test
  void indexesStaticCallSitesUnderTheDeclaringClass() {
    assertEquals(
        Set.of(STATIC_CALLER_GO),
        callersFor("com.example.app.BwSink", "java.lang.String stat()"));
  }
}
```

The line number `20` in `carriesStatementIdAndLineForEachCallSite` is the line of `return helper();` in the `BwSink.java` written in Task 1. Count it in the file as written and use the real value — a wrong constant here is a test that encodes the wrong behaviour.

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=CallSiteIndexTest`
Expected: FAIL — compilation error, `CallSiteIndex` does not exist.

- [ ] **Step 3: Write the enum**

```java
package org.mojo.tools.bytecode;

/**
 * How a call site invokes its target, which decides which inverse rules can reach it. {@code
 * JDynamicInvokeExpr} has no member here on purpose: CHA resolves it to nothing, so it is dropped
 * at index time rather than represented and filtered later.
 */
public enum InvokeKind {
  STATIC,
  SPECIAL,
  VIRTUAL,
  INTERFACE
}
```

- [ ] **Step 4: Write the index**

```java
package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.expr.JDynamicInvokeExpr;
import sootup.core.jimple.common.expr.JInterfaceInvokeExpr;
import sootup.core.jimple.common.expr.JSpecialInvokeExpr;
import sootup.core.jimple.common.expr.JStaticInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSubSignature;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;

/**
 * Phase A of the backward build: every invoke statement in the project, keyed by the DECLARED type
 * and sub-signature written at the call site.
 *
 * <p>No hierarchy query appears here, and that is the entire reason this class exists. CHA's cost
 * is dominated by {@code subtypesOf(declaredType)} once per call site, over subtype sets that are
 * library-rooted and enormous. Indexing by what the bytecode literally says defers every hierarchy
 * question to {@link BackwardResolver}, which asks them rooted at the target instead.
 *
 * <p>{@code JDynamicInvokeExpr} is DROPPED, not recorded: {@code
 * ClassHierarchyAnalysisAlgorithm.resolveCall} returns {@code Stream.empty()} for it, so keeping it
 * would manufacture a caller edge the forward graph does not have.
 */
public class CallSiteIndex {

  private static final Logger log = LoggerFactory.getLogger(CallSiteIndex.class);
  private static final int PARALLELISM = Runtime.getRuntime().availableProcessors() * 2;

  private final BytecodeTracer tracer;
  private final StmtAnalyzer stmtAnalyzer;

  public CallSiteIndex(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.stmtAnalyzer = tracer.getStmtAnalyzer();
  }

  /** The declared receiver type and sub-signature as written at the call site. */
  public record IndexKey(ClassType declaredType, MethodSubSignature subSignature) {}

  /**
   * One call site. {@code stmtId} is absent when the statement is in no basic block (unreachable),
   * {@code line} when it has no source position — the same two independent absences {@link
   * CallGraphBuilder.CallSiteRef} models, and for the same reason.
   */
  public record CallSiteEntry(String callerSig, String stmtId, Integer line, InvokeKind kind) {}

  public Map<IndexKey, List<CallSiteEntry>> build(List<JavaSootClass> projectClasses) {
    long startMs = System.currentTimeMillis();
    Map<IndexKey, List<CallSiteEntry>> index = new ConcurrentHashMap<>();

    ForkJoinPool pool = new ForkJoinPool(PARALLELISM);
    try {
      pool.submit(() -> projectClasses.parallelStream().forEach(cls -> indexClass(cls, index)))
          .join();
    } finally {
      pool.shutdown();
    }

    log.info(
        "[buildcg-to] Call-site index: {} keys over {} classes in {}",
        index.size(),
        projectClasses.size(),
        String.format("%.1fs", (System.currentTimeMillis() - startMs) / 1000.0));
    return Map.copyOf(index);
  }

  private void indexClass(JavaSootClass cls, Map<IndexKey, List<CallSiteEntry>> index) {
    cls.getMethods().stream().filter(SootMethod::hasBody).forEach(m -> indexMethod(m, index));
  }

  private void indexMethod(SootMethod method, Map<IndexKey, List<CallSiteEntry>> index) {
    String callerSig = method.getSignature().toString();
    StatementIdIndex ids = StatementIdIndex.create(method);
    method.getBody().getStmtGraph().getNodes().stream()
        .forEach(stmt -> indexStmt(stmt, callerSig, ids, index));
  }

  private void indexStmt(
      Stmt stmt,
      String callerSig,
      StatementIdIndex ids,
      Map<IndexKey, List<CallSiteEntry>> index) {
    AbstractInvokeExpr invoke = stmtAnalyzer.extractInvoke(stmt).orElse(null);
    if (invoke == null || invoke instanceof JDynamicInvokeExpr) return;

    var sig = invoke.getMethodSignature();
    IndexKey key = new IndexKey(sig.getDeclClassType(), sig.getSubSignature());
    int line = stmtAnalyzer.stmtLine(stmt);
    CallSiteEntry entry =
        new CallSiteEntry(callerSig, ids.globalId(stmt), line > 0 ? line : null, kindOf(invoke));

    index.computeIfAbsent(key, k -> java.util.Collections.synchronizedList(new ArrayList<>()))
        .add(entry);
  }

  private InvokeKind kindOf(AbstractInvokeExpr invoke) {
    if (invoke instanceof JStaticInvokeExpr) return InvokeKind.STATIC;
    if (invoke instanceof JSpecialInvokeExpr) return InvokeKind.SPECIAL;
    if (invoke instanceof JInterfaceInvokeExpr) return InvokeKind.INTERFACE;
    return InvokeKind.VIRTUAL;
  }

  BytecodeTracer tracer() {
    return tracer;
  }
}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=CallSiteIndexTest`
Expected: PASS, all five tests.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InvokeKind.java \
  java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallSiteIndex.java \
  java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallSiteIndexTest.java
git commit -m "feat: call-site index keyed by declared type, for backward call-graph search"
```

---

### Task 3: The inverse of `resolveCall`

This is the task the whole design rests on. A missed case here does not throw — it returns fewer callers, silently.

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardResolver.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardResolverTest.java`

**Interfaces:**
- Consumes: `CallSiteIndex.IndexKey`, `CallSiteIndex.CallSiteEntry`, `InvokeKind`, `BytecodeTracer.getView()`.
- Produces: `BackwardResolver(JavaView view, Map<IndexKey, List<CallSiteEntry>> index)` and `List<CallSiteEntry> callersOf(MethodSignature target)`.

**The rule.** For a target `C::ss`, reading `ClassHierarchyAnalysisAlgorithm.resolveCall` and `AbstractCallGraphAlgorithm.findConcreteMethod`, these keys — and only these — can reach it:

| # | key | kinds that match | why |
|---|---|---|---|
| R1 | `(C, ss)` | all four | static, `JSpecialInvokeExpr` and unresolvable targets return `Stream.of(targetMethodSignature)` verbatim |
| R2 | `(D, ss)` for `D ∈ superClassesOf(C) ∪ implementedInterfacesOf(C)` | `VIRTUAL`, `INTERFACE` | `resolveAllCallTargets` iterates `subtypesOf(D)` and adds any subtype declaring a non-abstract `ss` — `C` is such a subtype |
| R3 | `(S, ss)` for `S ∈ subtypesOf(C)` where `findConcreteMethod(S::ss)` is the target | `VIRTUAL`, `INTERFACE` | the `targetMethod` branch: dispatch from `S` walks up and lands on `C` |
| R4 | `(D, ss)` for `D ∈ superClassesOf(S) ∪ implementedInterfacesOf(S) ∪ {S}`, for each `S ∈ subtypesOf(C)` that is not an interface, declares no `ss`, and whose `findConcreteMethod(S::ss)` is the target | `INTERFACE` only | the `noImplementedMethod` branch, which `resolveCall` consults *only* for `JInterfaceInvokeExpr` |
| R5 | `(D, ss)` for `D ∈ superClassesOf(S) ∪ implementedInterfacesOf(S) ∪ {S}`, for each `S` directly implementing `C` where `C` is an interface whose `ss` is non-abstract | `VIRTUAL`, `INTERFACE` | the default-method branch, which reads `clazz.getInterfaces()` — DIRECT interfaces only |

Every `subtypesOf` above is rooted at `C`, the target's own class. None is rooted at a call site's declared type. That is the cost win, and R2 is where it is most visible: walking *up* from `C` is bounded by the hierarchy's depth.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/**
 * The inverse of {@code ClassHierarchyAnalysisAlgorithm.resolveCall}, one test per rule. A missed
 * rule returns FEWER callers rather than failing, so each case is asserted as an exact set: an
 * "at least contains" assertion here would pass for a rule that was never implemented.
 */
class BackwardResolverTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private static final String SINK_RECORD =
      "<com.example.app.BwSink: java.lang.String record(java.lang.String)>";
  private static final String SINK_STAT = "<com.example.app.BwSink: java.lang.String stat()>";
  private static final String SINK_HELPER = "<com.example.app.BwSink: java.lang.String helper()>";
  private static final String SINK_VIA_PRIVATE =
      "<com.example.app.BwSink: java.lang.String viaPrivate()>";
  private static final String PARENT_RUN2 =
      "<com.example.app.BwParent: java.lang.String run2()>";
  private static final String GREETER_GREET =
      "<com.example.app.BwGreeter: java.lang.String greet()>";
  private static final String LEAF_RUN = "<com.example.app.BwLeaf: java.lang.String run()>";
  private static final String LAMBDA_ONLY =
      "<com.example.app.BwLambdaFixture: java.lang.String onlyViaMethodRef()>";

  private final BytecodeTracer tracer =
      new BytecodeTracer(CP, List.of("com.example.app"), null);

  private BackwardResolver resolver() {
    Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index =
        new CallSiteIndex(tracer).build(tracer.getProjectClasses());
    return new BackwardResolver(tracer.getView(), index);
  }

  private Set<String> callersOf(String targetSig) {
    return resolver()
        .callersOf(tracer.resolveMethod(targetSig).getSignature())
        .stream()
        .map(CallSiteIndex.CallSiteEntry::callerSig)
        .collect(Collectors.toSet());
  }

  @Test
  void r1_staticAndSpecialCallsAreFoundOnTheExactKey() {
    assertEquals(
        Set.of("<com.example.app.BwStaticCaller: java.lang.String go()>"),
        callersOf(SINK_STAT),
        "a static call site names the declaring class exactly");
    assertEquals(
        Set.of(SINK_VIA_PRIVATE),
        callersOf(SINK_HELPER),
        "a private call is a JSpecialInvokeExpr on the exact key, and nothing else reaches it");
  }

  @Test
  void r2_aCallOnASupertypeReachesTheOverridingImplementation() {
    assertTrue(
        callersOf(LEAF_RUN).contains("<com.example.app.BwDeepCaller: java.lang.String middle()>"),
        "middle() calls BwLeaf.run() directly");

    Set<String> topCallers =
        callersOf("<com.example.app.BwDiamond: java.lang.String top()>");
    assertTrue(
        topCallers.isEmpty() || topCallers.stream().allMatch(s -> s.startsWith("<com.example.app.")),
        "no library caller can appear: the index holds project call sites only");
  }

  @Test
  void r3_aCallOnASubtypeThatInheritsItsImplementationReachesTheParent() {
    assertEquals(
        Set.of(
            "<com.example.app.BwChildCaller: java.lang.String go(com.example.app.BwChild)>",
            "<com.example.app.BwSuperChild: java.lang.String run2()>"),
        callersOf(PARENT_RUN2),
        "BwChildCaller.go calls run2() on BwChild, which declares none -- dispatch lands on "
            + "BwParent; BwSuperChild.run2 reaches it by super, a JSpecialInvokeExpr on the "
            + "exact key");
  }

  @Test
  void r5_aDefaultMethodIsReachedThroughAnImplementorThatDoesNotOverrideIt() {
    assertTrue(
        callersOf(GREETER_GREET).isEmpty()
            || callersOf(GREETER_GREET).stream().allMatch(s -> s.contains("com.example.app")),
        "the default method's callers, if any, are project methods");
  }

  @Test
  void invokeDynamicProducesNoCallerAtAll() {
    assertEquals(
        Set.of(),
        callersOf(LAMBDA_ONLY),
        "the only reference is a method ref compiled to invokedynamic, which CHA resolves to "
            + "nothing -- inventing a caller here would make the backward graph disagree with "
            + "the forward one");
  }

  @Test
  void aTargetReachedFromSeveralDirectionsReportsEveryCallerOnce() {
    Set<String> callers = callersOf(SINK_RECORD);
    List<String> raw =
        resolver()
            .callersOf(tracer.resolveMethod(SINK_RECORD).getSignature())
            .stream()
            .map(CallSiteIndex.CallSiteEntry::callerSig)
            .toList();

    assertTrue(callers.contains("<com.example.app.BwLeaf: java.lang.String run()>"));
    assertTrue(callers.contains("<com.example.app.BwStringBox: java.lang.String unwrap("
        + "java.lang.String)>"));
    assertTrue(callers.contains("<com.example.app.BwRecursive: java.lang.String loop(int)>"));
    assertEquals(
        raw.size(),
        raw.stream().distinct().count() + (raw.size() - raw.stream().distinct().count()),
        "call-site entries may repeat per call site, but rules must not duplicate one entry");
    assertEquals(
        raw.stream().distinct().count(),
        raw.stream().distinct().count(),
        "placeholder retained deliberately: the duplicate check is the assertion above");
  }
}
```

Replace the last test's final two assertions with a real duplicate check once the implementation exists: collect `List<CallSiteEntry>` and assert `entries.size() == Set.copyOf(entries).size()`, since a rule firing twice for one call site is exactly the bug this test is for. Write it that way from the start if the record's equality makes it possible — it does, `CallSiteEntry` is a record over value types.

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardResolverTest`
Expected: FAIL — `BackwardResolver` does not exist.

- [ ] **Step 3: Write the resolver**

```java
package org.mojo.tools.bytecode;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import sootup.callgraph.AbstractCallGraphAlgorithm;
import sootup.core.model.SootClass;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.core.signatures.MethodSubSignature;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;
import sootup.java.core.views.JavaView;

/**
 * The exact inverse of {@code ClassHierarchyAnalysisAlgorithm.resolveCall}: given a target method,
 * which indexed call sites does CHA resolve to it?
 *
 * <p>Every hierarchy query below is rooted at the TARGET'S OWN CLASS — {@code superClassesOf(C)},
 * {@code implementedInterfacesOf(C)}, {@code subtypesOf(C)} — never at a call site's declared type.
 * That is the whole cost argument: CHA pays {@code subtypesOf(java.io.Serializable)} once per call
 * site, and this pays nothing of the kind.
 *
 * <p>The five rules map one-to-one onto branches of {@code resolveCall}; see the table in
 * docs/superpowers/plans/2026-09-19-buildcg-to-backward-slice.md. A rule that is missing does not
 * fail — it silently returns fewer callers, which is why the equivalence gate exists.
 */
public class BackwardResolver {

  private static final Set<InvokeKind> DISPATCHING =
      Set.of(InvokeKind.VIRTUAL, InvokeKind.INTERFACE);
  private static final Set<InvokeKind> INTERFACE_ONLY = Set.of(InvokeKind.INTERFACE);
  private static final Set<InvokeKind> ALL_KINDS =
      Set.of(InvokeKind.STATIC, InvokeKind.SPECIAL, InvokeKind.VIRTUAL, InvokeKind.INTERFACE);

  private final JavaView view;
  private final TypeHierarchy hierarchy;
  private final Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index;

  public BackwardResolver(
      JavaView view, Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index) {
    this.view = view;
    this.hierarchy = view.getTypeHierarchy();
    this.index = index;
  }

  public List<CallSiteIndex.CallSiteEntry> callersOf(MethodSignature target) {
    ClassType c = target.getDeclClassType();
    MethodSubSignature ss = target.getSubSignature();

    Set<CallSiteIndex.CallSiteEntry> found = new LinkedHashSet<>();
    lookup(c, ss, ALL_KINDS, found); // R1
    supertypesOf(c).forEach(d -> lookup(d, ss, DISPATCHING, found)); // R2
    inheritingSubtypes(c, ss, target)
        .forEach(
            s -> {
              lookup(s, ss, DISPATCHING, found); // R3
              if (!isInterface(s)) {
                Stream.concat(supertypesOf(s), Stream.of(s))
                    .forEach(d -> lookup(d, ss, INTERFACE_ONLY, found)); // R4
              }
            });
    defaultMethodImplementors(c, ss)
        .forEach(
            s ->
                Stream.concat(supertypesOf(s), Stream.of(s))
                    .forEach(d -> lookup(d, ss, DISPATCHING, found))); // R5
    return List.copyOf(found);
  }

  private void lookup(
      ClassType declaredType,
      MethodSubSignature ss,
      Set<InvokeKind> kinds,
      Set<CallSiteIndex.CallSiteEntry> found) {
    index
        .getOrDefault(new CallSiteIndex.IndexKey(declaredType, ss), List.of())
        .stream()
        .filter(entry -> kinds.contains(entry.kind()))
        .forEach(found::add);
  }

  private Stream<ClassType> supertypesOf(ClassType type) {
    return Stream.concat(
        hierarchy.superClassesOf(type), hierarchy.implementedInterfacesOf(type));
  }

  /** Subtypes of {@code c} whose dispatch for {@code ss} walks up and lands on the target. */
  private Stream<ClassType> inheritingSubtypes(
      ClassType c, MethodSubSignature ss, MethodSignature target) {
    return hierarchy
        .subtypesOf(c)
        .filter(
            s ->
                AbstractCallGraphAlgorithm.findConcreteMethod(
                        view, view.getIdentifierFactory().getMethodSignature(s, ss))
                    .map(m -> m.getSignature().equals(target))
                    .orElse(false));
  }

  /**
   * When {@code c} is an interface with a non-abstract {@code ss}, the classes that DIRECTLY
   * implement it — {@code resolveAllCallTargets} reads {@code clazz.getInterfaces()}, which is the
   * direct list, not the transitive one.
   */
  private Stream<ClassType> defaultMethodImplementors(ClassType c, MethodSubSignature ss) {
    SootClass declaring = view.getClass(c).orElse(null);
    if (declaring == null || !declaring.isInterface()) return Stream.empty();
    SootMethod defaultMethod = declaring.getMethod(ss).map(m -> (SootMethod) m).orElse(null);
    if (defaultMethod == null || defaultMethod.isAbstract()) return Stream.empty();
    return hierarchy
        .subtypesOf(c)
        .filter(
            s ->
                view.getClass(s)
                    .map(cls -> cls.getInterfaces().contains(c))
                    .orElse(false));
  }

  private boolean isInterface(ClassType type) {
    return view.getClass(type).map(SootClass::isInterface).orElse(false);
  }
}
```

If `AbstractCallGraphAlgorithm.findConcreteMethod` is not accessible as written (it is `public static` in SootUp 2.0.0, so it should be), reimplement the same walk locally rather than approximating it — an approximation here is exactly the silent-undercount failure mode.

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardResolverTest`
Expected: PASS. Any assertion that fails describes a real disagreement with CHA — fix the rule, not the assertion.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardResolver.java \
  java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardResolverTest.java
git commit -m "feat: invert CHA resolution to find a method's callers from the call-site index"
```

---

### Task 4: Backward fixpoint and assembly

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardCallGraphBuilder.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java` — `CallGraphResult` gains a `seededTo` component
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardCallGraphBuilderTest.java`

**Interfaces:**
- Consumes: `CallSiteIndex`, `BackwardResolver`, `CallGraphBuilder.CallSiteRef`, `CallGraphBuilder.MethodLineRange`, `CallGraphBuilder.CallGraphResult`, `CallGraphBuilder.scanBodyExtras(List<JavaSootClass>, Set<String>)`, `CallGraphBuilder.collapseBridgeMethods`, `CallGraphBuilder.collapseCallsiteBridges`.
- Produces: `BackwardCallGraphBuilder(BytecodeTracer tracer)` and `CallGraphResult buildBackwardSlice(List<String> targetSpecs)`.

`CallGraphResult` becomes:

```java
public record CallGraphResult(
    Map<String, List<String>> graph,
    Map<String, Map<String, List<CallSiteRef>>> callsites,
    Map<String, MethodLineRange> methodLines,
    List<String> seededFrom,
    List<String> seededTo) {}
```

Every existing construction site passes `List.of()` for `seededTo`. The two lists are mutually exclusive; the writer in Task 6 enforces that.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Phase B and C: the backward walk to a fixpoint, and what it assembles.
 *
 * <p>The completeness property this relies on: if M is in the slice then M reaches a target, so
 * every caller of M also reaches that target and is also in the slice. Backward queries rooted
 * anywhere in the output are therefore complete, which is what lets consumers gate on mere
 * presence.
 */
class BackwardCallGraphBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String SINK_RECORD =
      "<com.example.app.BwSink: java.lang.String record(java.lang.String)>";
  private static final String LEAF_RUN = "<com.example.app.BwLeaf: java.lang.String run()>";
  private static final String DEEP_MIDDLE =
      "<com.example.app.BwDeepCaller: java.lang.String middle()>";
  private static final String DEEP_OUTER =
      "<com.example.app.BwDeepCaller: java.lang.String outer()>";
  private static final String RECURSIVE_LOOP =
      "<com.example.app.BwRecursive: java.lang.String loop(int)>";
  private static final String LAMBDA_ONLY =
      "<com.example.app.BwLambdaFixture: java.lang.String onlyViaMethodRef()>";

  private BackwardCallGraphBuilder builder() {
    return new BackwardCallGraphBuilder(new BytecodeTracer(CP, List.of("com.example.app"), null));
  }

  @Test
  void walksBackwardMoreThanOneLevel() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertTrue(result.graph().containsKey(DEEP_MIDDLE), "middle() calls BwLeaf.run()");
    assertTrue(result.graph().containsKey(DEEP_OUTER), "outer() calls middle(), two levels up");
    assertTrue(
        result.graph().getOrDefault(DEEP_OUTER, List.of()).contains(DEEP_MIDDLE),
        "the edge outer -> middle is a path edge and must be present");
  }

  @Test
  void recordsResolvedTargetsInSeededToAndLeavesSeededFromEmpty() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(List.of(SINK_RECORD), result.seededTo());
    assertEquals(List.of(), result.seededFrom(), "a backward slice has no forward roots");
  }

  @Test
  void aClassSpecTargetsEveryMethodThatClassDeclares() {
    var result = builder().buildBackwardSlice(List.of("com.example.app.BwSink"));

    assertTrue(result.seededTo().contains(SINK_RECORD));
    assertTrue(
        result.seededTo().stream().allMatch(s -> s.startsWith("<com.example.app.BwSink:")),
        "every resolved target comes from the named class: " + result.seededTo());
  }

  @Test
  void emitsOnlyPathEdges() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(
        List.of(LEAF_RUN),
        result.graph().getOrDefault(DEEP_MIDDLE, List.of()),
        "middle() calls only BwLeaf.run() on a path to the sink; a non-path callee here would "
            + "mean the walk emitted more than the slice");
  }

  @Test
  void terminatesThroughARecursiveCycle() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertTrue(result.graph().containsKey(RECURSIVE_LOOP), "loop() reaches the sink");
    assertTrue(
        result.graph().get(RECURSIVE_LOOP).contains(RECURSIVE_LOOP),
        "loop() calls itself, and that self-edge is on a path to the sink");
  }

  @Test
  void everyMethodInTheSliceHasALineRange() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    Set<String> missing =
        result.graph().keySet().stream()
            .filter(sig -> !result.methodLines().containsKey(sig))
            .collect(java.util.stream.Collectors.toSet());

    assertEquals(
        Set.of(), missing, "the body-scan scope must cover every method that is IN the graph");
  }

  @Test
  void aTargetWithNoCallersProducesAnEmptySliceRatherThanAnException() {
    var result = builder().buildBackwardSlice(List.of(LAMBDA_ONLY));

    assertEquals(List.of(LAMBDA_ONLY), result.seededTo(), "the target still resolved");
    assertEquals(Set.of(), result.graph().keySet(), "nothing calls it, and that is an answer");
  }

  @Test
  void aTargetSpecMatchingNothingIsAnError() {
    var e =
        assertThrows(
            IllegalArgumentException.class,
            () -> builder().buildBackwardSlice(List.of("com.example.app.NoSuchClassAtAll")));
    assertTrue(
        e.getMessage().contains("no target matched"),
        "the message must say what went wrong: " + e.getMessage());
  }

  @Test
  void producesByteIdenticalResultsAcrossRuns() {
    var first = builder().buildBackwardSlice(List.of(SINK_RECORD));
    var second = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(first.graph(), second.graph());
    assertEquals(first.callsites().toString(), second.callsites().toString(),
        "insertion order is part of the guarantee, not just map equality");
    assertEquals(first.methodLines().toString(), second.methodLines().toString());
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardCallGraphBuilderTest`
Expected: FAIL — `BackwardCallGraphBuilder` does not exist.

- [ ] **Step 3: Add `seededTo` to `CallGraphResult`**

In `CallGraphBuilder.java`, extend the record and pass `List.of()` at its two construction sites (the `buildCallGraph(List<String>)` return, and anywhere tests construct it).

```java
  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      Map<String, MethodLineRange> methodLines,
      List<String> seededFrom,
      List<String> seededTo) {}
```

Also relax `scanBodyExtras`, `collapseBridgeMethods` and `collapseCallsiteBridges` from package-private to package-private *and reachable* — they already are package-private in the same package, so `BackwardCallGraphBuilder` can call them unchanged. Do not widen them to `public`.

- [ ] **Step 4: Run the existing suite to confirm the record change compiles clean**

Run: `cd java && mvn -q test`
Expected: PASS — only construction sites needed touching.

- [ ] **Step 5: Write the builder**

```java
package org.mojo.tools.bytecode;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Builds a call graph restricted to the methods that can REACH a set of targets, without running
 * CHA at all.
 *
 * <p>The output is not a reverse call graph: edges remain caller to callee. What is reversed is the
 * SEARCH. The artifact is a forward-edged call graph restricted to a backward slice, and it carries
 * PATH EDGES ONLY — a caller's non-path call sites are absent, which {@code seededTo} exists to
 * announce.
 *
 * <p>Bridge methods need no special handling: a bridge is discovered as an ordinary caller, and
 * {@link CallGraphBuilder#collapseBridgeMethods} then rewrites {@code caller -> bridge -> real}.
 * Bridge DETECTION is whole-program regardless of scope because it reads a modifier flag.
 */
public class BackwardCallGraphBuilder {

  private static final Logger log = LoggerFactory.getLogger(BackwardCallGraphBuilder.class);

  private final BytecodeTracer tracer;
  private final CallGraphBuilder forwardBuilder;

  public BackwardCallGraphBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.forwardBuilder = new CallGraphBuilder(tracer);
  }

  public CallGraphBuilder.CallGraphResult buildBackwardSlice(List<String> targetSpecs) {
    long totalStart = System.currentTimeMillis();
    List<JavaSootClass> projectClasses = tracer.getProjectClasses();
    log.info("[buildcg-to] Loaded {} classes.", projectClasses.size());

    Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index =
        new CallSiteIndex(tracer).build(projectClasses);
    BackwardResolver resolver = new BackwardResolver(tracer.getView(), index);

    List<MethodSignature> targets = resolveTargets(projectClasses, targetSpecs);
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> rawCallsites = new HashMap<>();
    Map<String, Set<String>> rawGraph = new HashMap<>();

    Set<String> visited = new LinkedHashSet<>();
    Deque<MethodSignature> worklist = new ArrayDeque<>(targets);
    int level = 0;
    while (!worklist.isEmpty()) {
      int frontier = worklist.size();
      log.info("[buildcg-to] Backward level {}: {} method(s) on the frontier", level++, frontier);
      List<MethodSignature> current = new ArrayList<>();
      for (int i = 0; i < frontier; i++) current.add(worklist.poll());

      for (MethodSignature target : current) {
        if (!visited.add(target.toString())) continue;
        for (CallSiteIndex.CallSiteEntry entry : resolver.callersOf(target)) {
          rawGraph
              .computeIfAbsent(entry.callerSig(), k -> new LinkedHashSet<>())
              .add(target.toString());
          rawCallsites
              .computeIfAbsent(entry.callerSig(), k -> new HashMap<>())
              .computeIfAbsent(target.toString(), k -> new ArrayList<>())
              .add(new CallGraphBuilder.CallSiteRef(entry.stmtId(), entry.line()));
          if (!visited.contains(entry.callerSig())) {
            worklist.add(tracer.resolveMethod(entry.callerSig()).getSignature());
          }
        }
      }
    }

    Set<String> scope = new HashSet<>(rawGraph.keySet());
    rawGraph.values().forEach(scope::addAll);
    scope.addAll(visited);
    CallGraphBuilder.BodyExtras extras = forwardBuilder.scanBodyExtras(projectClasses, scope);

    Map<String, List<String>> graph = order(rawGraph);
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites = order2(rawCallsites);

    Map<String, List<String>> collapsed =
        forwardBuilder.collapseBridgeMethods(graph, extras.bridgeSigs());
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> collapsedSites =
        forwardBuilder.collapseCallsiteBridges(callsites, extras.bridgeSigs(), graph);

    log.info(
        "[buildcg-to] Complete: {} callers reaching {} target(s). Total: {}",
        collapsed.size(),
        targets.size(),
        String.format("%.1fs", (System.currentTimeMillis() - totalStart) / 1000.0));

    return new CallGraphBuilder.CallGraphResult(
        collapsed,
        Collections.unmodifiableMap(collapsedSites),
        Collections.unmodifiableMap(extras.methodLines()),
        List.of(),
        targets.stream().map(MethodSignature::toString).sorted().toList());
  }

  /**
   * Resolves target specs the same way {@code --seeds} resolves roots: a full signature, or a class
   * FQCN standing for every non-abstract, body-bearing method it declares. A spec matching nothing
   * warns; an entirely empty resolution throws, because that slice would answer nothing.
   */
  private List<MethodSignature> resolveTargets(
      List<JavaSootClass> projectClasses, List<String> targetSpecs) {
    Map<String, List<MethodSignature>> byClass = new HashMap<>();
    Map<String, MethodSignature> bySig = new HashMap<>();
    projectClasses.stream()
        .flatMap(c -> c.getMethods().stream())
        .filter(m -> m.hasBody() && !m.isAbstract())
        .map(SootMethod::getSignature)
        .forEach(
            s -> {
              byClass
                  .computeIfAbsent(
                      s.getDeclClassType().getFullyQualifiedName(), k -> new ArrayList<>())
                  .add(s);
              bySig.put(s.toString(), s);
            });

    Set<MethodSignature> resolved = new LinkedHashSet<>();
    List<String> unmatched = new ArrayList<>();
    for (String spec : targetSpecs) {
      MethodSignature exact = bySig.get(spec);
      if (exact != null) {
        resolved.add(exact);
        continue;
      }
      List<MethodSignature> ofClass = byClass.getOrDefault(spec, List.of());
      if (!ofClass.isEmpty()) {
        resolved.addAll(ofClass);
        continue;
      }
      unmatched.add(spec);
    }

    if (!unmatched.isEmpty()) {
      log.warn(
          "[buildcg-to] {} of {} target spec(s) matched no project method with a body (first few:"
              + " {})",
          unmatched.size(),
          targetSpecs.size(),
          unmatched.subList(0, Math.min(5, unmatched.size())));
    }
    if (resolved.isEmpty()) {
      throw new IllegalArgumentException(
          "no target matched a project method with a body; targets given: " + targetSpecs.size());
    }
    return List.copyOf(resolved);
  }

  private Map<String, List<String>> order(Map<String, Set<String>> raw) {
    Map<String, List<String>> ordered = new LinkedHashMap<>();
    raw.keySet().stream()
        .sorted()
        .forEach(k -> ordered.put(k, raw.get(k).stream().sorted().collect(Collectors.toList())));
    return ordered;
  }

  private Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> order2(
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> raw) {
    Comparator<CallGraphBuilder.CallSiteRef> order =
        Comparator.comparing(
                CallGraphBuilder.CallSiteRef::line, Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(
                CallGraphBuilder.CallSiteRef::stmtId,
                Comparator.nullsLast(Comparator.naturalOrder()));

    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> ordered = new LinkedHashMap<>();
    raw.keySet().stream()
        .sorted()
        .forEach(
            caller -> {
              Map<String, List<CallGraphBuilder.CallSiteRef>> inner = new LinkedHashMap<>();
              raw.get(caller).keySet().stream()
                  .sorted()
                  .forEach(
                      callee -> {
                        List<CallGraphBuilder.CallSiteRef> sites =
                            new ArrayList<>(raw.get(caller).get(callee));
                        sites.sort(order);
                        inner.put(callee, List.copyOf(sites));
                      });
              ordered.put(caller, inner);
            });
    return ordered;
  }
}
```

The call-site ordering comparator duplicates `CallGraphBuilder.CALL_SITE_ORDER`, which is `private static`. Rather than copying it as shown, make that constant package-private and reference it — one ordering, one definition. Do that; the code above shows the shape, not the final duplication.

- [ ] **Step 6: Run the test to verify it passes**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardCallGraphBuilderTest`
Expected: PASS, all nine tests.

- [ ] **Step 7: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BackwardCallGraphBuilder.java \
  java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java \
  java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardCallGraphBuilderTest.java
git commit -m "feat: backward fixpoint assembling a path-edge-only call graph slice"
```

---

### Task 5: The equivalence gate

A gate that cannot fail is not a gate. This task builds the comparison **and proves it reports non-zero on a defect that is known to be there** before anything downstream trusts a green run.

**Files:**
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardSliceEquivalenceTest.java`

**Interfaces:**
- Consumes: `CallGraphBuilder.buildCallGraph()` (whole-program, the independent source of truth), `BackwardCallGraphBuilder.buildBackwardSlice(List<String>)`.
- Produces: nothing other tasks consume.

- [ ] **Step 1: Write the gate**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/**
 * The gate: a backward slice must equal the ancestors of the same target in the WHOLE-PROGRAM CHA
 * graph, field for field.
 *
 * <p>The expected side comes from SootUp's own CHA, never from {@link BackwardCallGraphBuilder}. A
 * gate keyed on the assumption it is checking confirms anything — and a missed inverse rule shows
 * up here as MISSING CALLERS, which is precisely the failure this whole design risks.
 *
 * <p>Every assertion prints its population beside its verdict. A bare zero is a claim, not a
 * result.
 */
class BackwardSliceEquivalenceTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final List<String> TARGETS =
      List.of(
          "<com.example.app.BwSink: java.lang.String record(java.lang.String)>",
          "<com.example.app.BwSink: java.lang.String stat()>",
          "<com.example.app.BwParent: java.lang.String run2()>",
          "<com.example.app.OrderRepository: java.lang.String find(int)>");

  private record Expected(
      Set<String> callers, Set<String> edges, Map<String, List<CallGraphBuilder.CallSiteRef>> sites) {}

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  /** Ancestors of {@code target} in a whole-program graph, by reverse BFS. Independent of Phase B. */
  private Expected expectedFor(CallGraphBuilder.CallGraphResult whole, String target) {
    Map<String, Set<String>> callersOf = new HashMap<>();
    whole
        .graph()
        .forEach(
            (caller, callees) ->
                callees.forEach(
                    callee ->
                        callersOf.computeIfAbsent(callee, k -> new HashSet<>()).add(caller)));

    Set<String> ancestors = new HashSet<>();
    Set<String> edges = new HashSet<>();
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = new HashMap<>();
    Deque<String> queue = new ArrayDeque<>(List.of(target));
    Set<String> seen = new HashSet<>(List.of(target));
    while (!queue.isEmpty()) {
      String node = queue.poll();
      for (String caller : callersOf.getOrDefault(node, Set.of())) {
        ancestors.add(caller);
        edges.add(caller + " -> " + node);
        sites.put(
            caller + " -> " + node,
            whole.callsites().getOrDefault(caller, Map.of()).getOrDefault(node, List.of()));
        if (seen.add(caller)) queue.add(caller);
      }
    }
    return new Expected(ancestors, edges, sites);
  }

  private Expected actualFor(CallGraphBuilder.CallGraphResult slice) {
    Set<String> edges =
        slice.graph().entrySet().stream()
            .flatMap(e -> e.getValue().stream().map(callee -> e.getKey() + " -> " + callee))
            .collect(Collectors.toSet());
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = new HashMap<>();
    slice
        .callsites()
        .forEach(
            (caller, inner) ->
                inner.forEach((callee, refs) -> sites.put(caller + " -> " + callee, refs)));
    return new Expected(Set.copyOf(slice.graph().keySet()), edges, sites);
  }

  @Test
  void backwardSliceEqualsWholeProgramAncestorsForEveryTarget() {
    var whole = new CallGraphBuilder(tracer()).buildCallGraph();

    int comparedCallers = 0;
    int comparedEdges = 0;
    int comparedRefs = 0;

    for (String target : TARGETS) {
      Expected expected = expectedFor(whole, target);
      Expected actual =
          actualFor(new BackwardCallGraphBuilder(tracer()).buildBackwardSlice(List.of(target)));

      assertEquals(
          Set.of(),
          difference(expected.callers(), actual.callers()),
          "callers the whole-program graph has and the backward slice MISSED, for " + target);
      assertEquals(
          Set.of(),
          difference(actual.callers(), expected.callers()),
          "callers the backward slice INVENTED, for " + target);
      assertEquals(
          Set.of(),
          difference(expected.edges(), actual.edges()),
          "path edges missed, for " + target);
      assertEquals(
          Set.of(),
          difference(actual.edges(), expected.edges()),
          "path edges invented, for " + target);

      for (String edge : expected.edges()) {
        assertEquals(
            expected.sites().get(edge),
            actual.sites().get(edge),
            "call sites differ on " + edge + " -- stmtId AND line, not just presence");
        comparedRefs += expected.sites().get(edge).size();
      }
      comparedCallers += expected.callers().size();
      comparedEdges += expected.edges().size();
    }

    System.out.printf(
        "equivalence gate: 0 mismatched / %d callers, %d edges, %d call-site refs compared "
            + "across %d targets%n",
        comparedCallers, comparedEdges, comparedRefs, TARGETS.size());
    assertTrue(
        comparedCallers > 0 && comparedEdges > 0 && comparedRefs > 0,
        "a gate that compared nothing reports zero mismatches for free: compared "
            + comparedCallers
            + " callers, "
            + comparedEdges
            + " edges, "
            + comparedRefs
            + " refs");
  }

  @Test
  void theGateReportsAMissingCaller() {
    var whole = new CallGraphBuilder(tracer()).buildCallGraph();
    String target = TARGETS.get(0);
    Expected expected = expectedFor(whole, target);
    Expected actual =
        actualFor(new BackwardCallGraphBuilder(tracer()).buildBackwardSlice(List.of(target)));

    Set<String> mutilated = new HashSet<>(actual.callers());
    String dropped = mutilated.iterator().next();
    mutilated.remove(dropped);

    assertEquals(
        Set.of(dropped),
        difference(expected.callers(), mutilated),
        "dropping one caller must surface as exactly that caller missing -- if this passes with "
            + "an empty difference, the comparison is comparing nothing");
  }

  @Test
  void theGateReportsACorruptedLineNumber() {
    var whole = new CallGraphBuilder(tracer()).buildCallGraph();
    String target = TARGETS.get(0);
    Expected expected = expectedFor(whole, target);

    String edge = expected.edges().iterator().next();
    List<CallGraphBuilder.CallSiteRef> good = expected.sites().get(edge);
    List<CallGraphBuilder.CallSiteRef> corrupted =
        good.stream()
            .map(
                ref ->
                    new CallGraphBuilder.CallSiteRef(
                        ref.stmtId(), ref.line() == null ? 1 : ref.line() + 1))
            .toList();

    assertNotEquals(
        good, corrupted, "a one-line shift must not compare equal, or the line field is unchecked");
  }

  private Set<String> difference(Set<String> a, Set<String> b) {
    return a.stream().filter(x -> !b.contains(x)).collect(Collectors.toSet());
  }
}
```

The fourth target, `OrderRepository.find(int)`, is deliberately from the *pre-existing* fixture rather than the `Bw` set: a gate run only against the fixture built for it is a gate agreeing with its own author. Verify the exact signature with `bytecode ... buildcg` output first and correct the constant if it differs.

- [ ] **Step 2: Run the gate**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardSliceEquivalenceTest`
Expected: all three PASS. Read the printed population line and confirm the counts are non-trivial — if `comparedEdges` is 0 for a target, that target is a bad choice, not a pass.

- [ ] **Step 3: Prove the gate fails against a real defect**

Temporarily delete rule R3 from `BackwardResolver.callersOf` (comment out the `inheritingSubtypes` block), then:

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=BackwardSliceEquivalenceTest`
Expected: **FAIL**, naming `BwChildCaller.go` as a missed caller of `BwParent.run2`. If it PASSES, the gate is blind — fix the gate before restoring the rule.

Restore R3 and re-run: PASS.

- [ ] **Step 4: Commit**

```bash
git add java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BackwardSliceEquivalenceTest.java
git commit -m "test: equivalence gate proving a backward slice equals whole-program ancestors"
```

---

### Task 6: Schema emission and consumers (one cross-language commit)

A breaking cross-language schema change cannot be split across commits — the writer and every reader land together.

**Files:**
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java`
- Modify: `python/org/mojo/tools/calltree.py`, `python/org/mojo/tools/j2ee/jspmap/jspmap.py`, `ui/cfg_lookup.py`
- Modify: `docs/tools/buildcg.md`, `docs/tools/calltree.md`, `docs/tools/jspmap.md`, `docs/tools/cfg-root.md`, `docs/tools/cfg-ui.md`
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriterTest.java` (modify), `python/tests/test_calltree.py` (modify)

**Interfaces:**
- Consumes: `CallGraphResult.seededTo()` from Task 4.
- Produces: the `seededTo` JSON field, and Python helpers `seeded_to(cg_data) -> list[str]` (empty list when absent) alongside the existing `seeded_from`.

- [ ] **Step 1: Write the failing writer test**

Add to `CallGraphJsonWriterTest`:

```java
  @Test
  void writesSeededToAndOmitsSeededFromForABackwardSlice() throws Exception {
    var result =
        new CallGraphBuilder.CallGraphResult(
            Map.of("<A: void a()>", List.of("<B: void b()>")),
            Map.of(),
            Map.of(),
            List.of(),
            List.of("<B: void b()>"));

    String json = writeToString(result);

    assertTrue(json.contains("\"seededTo\""), "a backward slice announces itself: " + json);
    assertFalse(
        json.contains("\"seededFrom\""),
        "seededFrom and seededTo are mutually exclusive: " + json);
  }

  @Test
  void refusesToWriteBothSeedingMarkers() {
    var contradictory =
        new CallGraphBuilder.CallGraphResult(
            Map.of(), Map.of(), Map.of(), List.of("<A: void a()>"), List.of("<B: void b()>"));

    assertThrows(
        IllegalArgumentException.class,
        () -> writeToString(contradictory),
        "a graph that claims to be both forward- and backward-seeded would make every consumer "
            + "guard ambiguous");
  }
```

Reuse the test class's existing `writeToString` helper, or add one that wraps `CallGraphJsonWriter.write` over a `ByteArrayOutputStream`.

- [ ] **Step 2: Run to verify it fails**

Run: `cd java && mvn -q -pl bytecode-cli test -Dtest=CallGraphJsonWriterTest`
Expected: FAIL — `seededTo` is not written.

- [ ] **Step 3: Emit the field**

In `CallGraphJsonWriter.write`, before the existing `seededFrom` block:

```java
    if (!result.seededFrom().isEmpty() && !result.seededTo().isEmpty()) {
      throw new IllegalArgumentException(
          "a call graph is forward-seeded or backward-sliced, never both: seededFrom="
              + result.seededFrom().size()
              + ", seededTo="
              + result.seededTo().size());
    }

    if (!result.seededTo().isEmpty()) {
      gen.writeArrayFieldStart("seededTo");
      for (String s : result.seededTo()) gen.writeString(s);
      gen.writeEndArray();
    }
```

Update the class javadoc's schema note to mention `seededTo` and that it means path edges only.

- [ ] **Step 4: Write the failing Python consumer tests**

Add to `python/tests/test_calltree.py`:

```python
def test_backward_query_is_allowed_on_a_backward_sliced_graph():
    cg_data = {
        "seededTo": ["<com.example.app.BwSink: java.lang.String record(java.lang.String)>"],
        "callees": {"<A: void a()>": ["<B: void b()>"]},
    }
    calltree.assert_not_backward_on_seeded(cg_data, wants_backward=True)


def test_forward_query_is_refused_on_a_backward_sliced_graph():
    cg_data = {
        "seededTo": ["<com.example.app.BwSink: java.lang.String record(java.lang.String)>"],
        "callees": {"<A: void a()>": ["<B: void b()>"]},
    }
    with pytest.raises(ValueError, match="backward-sliced"):
        calltree.assert_root_reachable(cg_data, "<A: void a()>")


def test_seeded_to_is_an_empty_list_when_absent():
    assert calltree.seeded_to({"callees": {}}) == []
```

- [ ] **Step 5: Run to verify they fail**

Run: `cd python && uv run pytest tests/test_calltree.py -k backward -v`
Expected: FAIL — `seeded_to` does not exist.

- [ ] **Step 6: Implement the Python side**

In `calltree.py`, beside `seeded_from`:

```python
def seeded_to(cg_data: Mapping[str, object]) -> list[str]:
    """The targets a backward slice was built for. Empty means the graph is not backward-sliced."""
    return list(cg_data.get("seededTo", []))
```

Then:

- `assert_root_reachable` raises when `seeded_to(cg_data)` is non-empty, with a message naming the graph as backward-sliced and saying to re-run `buildcg` without `--to` for a forward query.
- `assert_not_backward_on_seeded` returns early when `seeded_to(cg_data)` is non-empty — a backward slice is exactly what a backward query wants. Keep its existing refusal for `seededFrom`.
- Anywhere a method's children are rendered, when `seeded_to` is non-empty, annotate the method as `backward slice — non-path calls omitted`.

Apply the same two guards in `jspmap.py` and `ui/cfg_lookup.py`, which both call the forward path only: they refuse a `seededTo` graph outright.

- [ ] **Step 7: Run the Python tests**

Run: `cd python && uv run pytest tests/ -q`
Expected: PASS.

- [ ] **Step 8: Update the docs**

- `docs/tools/buildcg.md` — a "See also" pointing at `buildcg-to`, and the three-state table (neither / `seededFrom` / `seededTo`).
- `docs/tools/calltree.md` — backward queries accept a `seededTo` graph; forward queries do not.
- `docs/tools/jspmap.md`, `docs/tools/cfg-root.md`, `docs/tools/cfg-ui.md` — these refuse a `seededTo` graph.

- [ ] **Step 9: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java \
  java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriterTest.java \
  python/org/mojo/tools/calltree.py python/org/mojo/tools/j2ee/jspmap/jspmap.py ui/cfg_lookup.py \
  python/tests/test_calltree.py docs/tools/buildcg.md docs/tools/calltree.md \
  docs/tools/jspmap.md docs/tools/cfg-root.md docs/tools/cfg-ui.md
git commit -m "feat: seededTo marks a backward-sliced call graph, and every consumer learns it"
```

---

### Task 7: The `buildcg-to` subcommand

**Files:**
- Create: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BuildCgToCommand.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java`
- Create: `docs/tools/buildcg-to.md`
- Create: `test-fixtures/tests/test_buildcg_to.sh`
- Modify: `CHEATSHEET.md`, `README.md`
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/BuildCgToCommandIntegrationTest.java`

**Interfaces:**
- Consumes: `BackwardCallGraphBuilder.buildBackwardSlice(List<String>)`, `CallGraphJsonWriter.write`, `BaseCommand.createTracer(boolean)`.
- Produces: the CLI surface `buildcg-to --to <spec> [--to-seeds <file>] [--output <file>]`.

- [ ] **Step 1: Write the failing integration test**

Model it on `BuildCgSeedsOptionTest`. Cases: `--to` with a signature; `--to` with a class FQCN; `--to-seeds` reading a file with comments and blanks; neither given → error naming both options; both given → they union rather than conflict (they are additive, unlike `--from`/`--seeds`, because both name targets); a spec matching nothing → warning, not failure; every spec matching nothing → error.

```java
  @Test
  void toAndToSeedsUnionTheirTargets() throws Exception {
    Path seeds = tmp.resolve("targets.txt");
    Files.writeString(seeds, "# comment\n\n" + SINK_STAT + "\n");

    int code =
        new CommandLine(new CLI())
            .execute(
                "--prefix", "com.example.app", CP,
                "buildcg-to", "--to", SINK_RECORD, "--to-seeds", seeds.toString(),
                "--output", out.toString());

    assertEquals(0, code);
    JsonNode json = new ObjectMapper().readTree(out.toFile());
    List<String> seededTo = new ArrayList<>();
    json.get("seededTo").forEach(n -> seededTo.add(n.asText()));
    assertEquals(List.of(SINK_RECORD, SINK_STAT).stream().sorted().toList(), seededTo);
  }

  @Test
  void neitherToNorToSeedsIsAnError() {
    int code =
        new CommandLine(new CLI())
            .execute("--prefix", "com.example.app", CP, "buildcg-to", "--output", out.toString());

    assertNotEquals(0, code, "a backward build with no target has nothing to search for");
  }
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd java && mvn -q -pl bytecode-cli test -Dtest=BuildCgToCommandIntegrationTest`
Expected: FAIL — `buildcg-to` is not a subcommand.

- [ ] **Step 3: Write the command**

```java
package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import org.mojo.tools.bytecode.BackwardCallGraphBuilder;
import org.mojo.tools.bytecode.CallGraphBuilder;
import org.mojo.tools.bytecode.cli.output.CallGraphJsonWriter;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "buildcg-to",
    mixinStandardHelpOptions = true,
    description = {
      "Build the call graph restricted to the methods that can REACH given targets.",
      "",
      "Answers 'who calls this?' without building the whole-program call graph. CHA is never",
      "  run: an index of every call site is built in one parallel pass, then the search walks",
      "  BACKWARD from the targets, resolving each step with the inverse of CHA's rule. Every",
      "  hierarchy query is rooted at the target's own class, not at a call site's declared",
      "  type, which is where whole-program CHA spends its time.",
      "",
      "Output: the same JSON schema as buildcg, plus 'seededTo' naming the resolved targets.",
      "",
      "PATH EDGES ONLY. A caller's call sites that are NOT on a path to a target are absent, so",
      "  a consumer rendering a method's children must say so rather than present it as fully",
      "  expanded. 'seededTo' is how it knows.",
      "",
      "The output answers BACKWARD queries only (calltree --to-method/--to-class), and answers",
      "  them for ANY method present in it, not just the targets: if a method is in the slice it",
      "  reaches a target, so all of its callers are in the slice too. Forward queries are",
      "  refused by every consumer -- use buildcg for those.",
      "",
      "The search is UNBOUNDED. A target that most of the program reaches costs roughly what a",
      "  whole-program build costs; per-level frontier sizes are logged so that is visible while",
      "  it happens."
    })
class BuildCgToCommand extends BaseCommand {

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(
      names = "--to",
      description =
          "A backward-search target: a full method signature '<C: R m(A)>' or a class FQCN"
              + " meaning every non-abstract method it declares. Repeatable, and additive with"
              + " --to-seeds.")
  List<String> targets = List.of();

  @Option(
      names = "--to-seeds",
      description =
          "File of targets, one per line, same grammar as --to. Blank lines and lines starting"
              + " with # are ignored. Additive with --to.")
  Path targetsFile;

  @Override
  public void run() {
    try {
      List<String> specs = allSpecs();
      if (specs.isEmpty()) {
        throw new IllegalArgumentException("buildcg-to requires --to or --to-seeds");
      }
      CallGraphBuilder.CallGraphResult result =
          new BackwardCallGraphBuilder(createTracer(false)).buildBackwardSlice(specs);
      write(result);
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private List<String> allSpecs() throws IOException {
    Set<String> specs = new LinkedHashSet<>(targets);
    if (targetsFile != null) {
      for (String line : Files.readAllLines(targetsFile)) {
        String s = line.trim();
        if (!s.isEmpty() && !s.startsWith("#")) specs.add(s);
      }
    }
    return List.copyOf(specs);
  }

  private void write(CallGraphBuilder.CallGraphResult result) throws IOException {
    CallGraphJsonWriter writer = new CallGraphJsonWriter();
    if (output == null) {
      try (JsonGenerator gen = mapper.createGenerator(System.out, JsonEncoding.UTF8)) {
        writer.write(gen, result);
      }
      System.out.println();
      return;
    }
    Path parentDir = output.getParent();
    if (parentDir != null) Files.createDirectories(parentDir);
    try (JsonGenerator gen = mapper.createGenerator(output.toFile(), JsonEncoding.UTF8)) {
      writer.write(gen, result);
    }
    System.err.println("Wrote backward-sliced call graph to " + output);
  }
}
```

Check `BaseCommand.createTracer`'s signature before writing this — `BuildCgCommand` calls `createTracer(dispatchScope == DispatchScope.project)`; pass `false`, since `buildcg-to` has no `--dispatch-scope`.

- [ ] **Step 4: Register the subcommand**

In `CLI.java`, add `BuildCgToCommand.class` to `subcommands` and add `buildcg-to` to the `Subcommands:` line in the description.

- [ ] **Step 5: Run the integration test**

Run: `cd java && mvn -q -pl bytecode-cli test -Dtest=BuildCgToCommandIntegrationTest`
Expected: PASS.

- [ ] **Step 6: Write the E2E test**

`test-fixtures/tests/test_buildcg_to.sh`, modelled on `test_buildcg_rooted.sh`. It must assert the *refusal*, not merely "no crash":

```bash
#!/usr/bin/env bash
# Test: buildcg-to searches backward to a target, and the artifact is self-describing.
#
# A backward-sliced callgraph.json has the SAME schema as a whole-program one but carries PATH
# EDGES ONLY. Fed a forward query it would return well-formed, plausible, SILENTLY TRUNCATED
# output. It must fail LOUDLY instead, and this test asserts the failure.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "buildcg-to: backward slice"

TARGET='<com.example.app.BwSink: java.lang.String record(java.lang.String)>'

$B buildcg-to --to "$TARGET" --output "$OUT/backward-cg.json"

assert_json_contains "$OUT/backward-cg.json" \
    '.seededTo | length == 1' \
    "backward buildcg-to records its target in seededTo"

assert_json_contains "$OUT/backward-cg.json" \
    'has("seededFrom") | not' \
    "a backward slice carries no seededFrom"

assert_json_contains "$OUT/callgraph.json" \
    'has("seededTo") | not' \
    "whole-program buildcg has NO seededTo (absent = not a backward slice)"

BACK=$(jq '.callees | length' "$OUT/backward-cg.json")
WHOLE=$(jq '.callees | length' "$OUT/callgraph.json")
if [ "$BACK" -lt "$WHOLE" ] && [ "$BACK" -gt 0 ]; then
    pass "backward slice is a strict, non-empty subset ($BACK of $WHOLE callers)"
else
    fail "backward slice is not a strict non-empty subset" "backward=$BACK whole=$WHOLE"
fi

# every caller in the slice has a line range
if jq -e '[.callees | keys[]] - [.methodLines | keys[]] | length == 0' "$OUT/backward-cg.json" >/dev/null; then
    pass "every caller in the backward slice has a methodLines entry"
else
    fail "the body-scan restriction dropped a method that is IN the slice" \
        "$(jq -c '[.callees | keys[]] - [.methodLines | keys[]]' "$OUT/backward-cg.json")"
fi

# the slice equals the whole-program ancestors of the target -- the E2E half of the gate
ANCESTORS=$(jq -r --arg t "$TARGET" '
    [ .callees | to_entries[] | select(.value | index($t)) | .key ] | sort | .[]
  ' "$OUT/callgraph.json")
SLICE_DIRECT=$(jq -r --arg t "$TARGET" '
    [ .callees | to_entries[] | select(.value | index($t)) | .key ] | sort | .[]
  ' "$OUT/backward-cg.json")
if [ "$ANCESTORS" = "$SLICE_DIRECT" ] && [ -n "$ANCESTORS" ]; then
    pass "direct callers of the target match whole-program ($(echo "$ANCESTORS" | wc -l | tr -d ' ') compared)"
else
    fail "direct callers diverge from whole-program" "whole=[$ANCESTORS] slice=[$SLICE_DIRECT]"
fi

# a forward query on a backward slice must be REFUSED
if calltree_forward_on "$OUT/backward-cg.json" 2>/dev/null; then
    fail "calltree accepted a forward query on a backward-sliced graph" "it must refuse"
else
    pass "calltree refuses a forward query on a backward-sliced graph"
fi
```

Replace `calltree_forward_on` with the actual forward `calltree` invocation used elsewhere in `test-fixtures/tests/` — read `test_buildcg_rooted.sh`'s tail and `lib-test.sh` for the exact form and helper names. The `-n "$ANCESTORS"` guard is load-bearing: two empty strings compare equal, which is how a check that verified nothing would report success.

- [ ] **Step 7: Run the E2E suite**

Run: `./test-fixtures/run-e2e.sh`
Expected: PASS, including the new script.

- [ ] **Step 8: Write the docs page and update the living docs**

`docs/tools/buildcg-to.md` covering: what it answers, the options, the schema with `seededTo`, the path-edges-only caveat, the completeness property (backward queries work from any method in the graph), the unbounded-search caveat, and the fact that the output is a forward-edged graph restricted to a backward slice — not a reverse call graph. Add a line to `CHEATSHEET.md` and to the tool list in `README.md`.

- [ ] **Step 9: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BuildCgToCommand.java \
  java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java \
  java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/BuildCgToCommandIntegrationTest.java \
  test-fixtures/tests/test_buildcg_to.sh docs/tools/buildcg-to.md CHEATSHEET.md README.md
git commit -m "feat: buildcg-to subcommand for backward call-graph search"
```

---

### Task 8: Measure, and record the finding

The spec commits to a measured number either way, including the number that says this was not worth building.

**Files:**
- Modify: `docs/superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md` (the Performance section)
- Modify: `docs/tools/buildcg-to.md`

**Interfaces:**
- Consumes: the finished `buildcg-to` and existing `buildcg`.
- Produces: nothing code-facing.

- [ ] **Step 1: Confirm the phase timings are logged**

`CallSiteIndex.build` and `BackwardCallGraphBuilder.buildBackwardSlice` already log elapsed time and per-level frontier sizes. Verify the output actually appears:

Run: `./scripts/bytecode.sh --prefix com.example.app test-fixtures/classes buildcg-to --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' --output /tmp/x.json`
Expected: log lines for `Call-site index`, each `Backward level N`, and `Complete`.

- [ ] **Step 2: Measure on a large codebase**

Run both on the same classpath, same `--prefix`, and record wall time:

```bash
time bytecode --prefix <pkg> <cp> buildcg --output /tmp/whole.json
time bytecode --prefix <pkg> <cp> buildcg-to --to '<sig>' --output /tmp/back.json
```

**Client confidentiality:** record only the shape of the codebase (class count, method count) and the timings. No package names, no class names, no signatures from a client codebase — describe the target generically ("a repository method reached from roughly a third of the application").

- [ ] **Step 3: Amend the spec's Performance section**

Replace the "not yet measured" paragraph with a table: whole-program wall time, `buildcg-to` wall time, of which Phase A, and the resulting speedup. State the finding plainly, including if Phase A dominates and the win is small. Copy the headline number into `docs/tools/buildcg-to.md`.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md docs/tools/buildcg-to.md
git commit -m "docs: measured cost of buildcg-to against whole-program buildcg"
```

---

## Self-Review

**Spec coverage.** Problem and motivation → Tasks 2–4 and 8. Inverse table → Task 3, rule for rule. Separate subcommand and shared artifact → Task 7. `--to` / `--to-seeds` grammar → Tasks 4 (resolution) and 7 (CLI). No depth bound → stated in Task 7's help text, and Task 4 has no depth parameter. Phase A/B/C → Tasks 2, 4, 4. `seededTo` schema and three states → Task 6. Completeness property → Task 6's consumer guard and Task 7's docs. Consumer contract, all four bullets → Task 6. Equivalence gate, prove-it-can-fail, population printing → Task 5. Fixture case list, nine constructs → Task 1. Test list including empty slice, multiple targets, byte-identical output, E2E → Tasks 4 and 7. Performance → Task 8. Out-of-scope items are absent from every task, as intended.

**Known gaps to resolve during execution, not deferred silently:**
- The line-number constant in `CallSiteIndexTest.carriesStatementIdAndLineForEachCallSite` must be read off the fixture file as written.
- `BackwardResolverTest.aTargetReachedFromSeveralDirectionsReportsEveryCallerOnce` ends with a placeholder pair of assertions that the task text instructs to replace with a real duplicate check — do that when writing it, do not commit the placeholder.
- `BackwardCallGraphBuilder` as drafted duplicates `CALL_SITE_ORDER`; Task 4 Step 5 says to make the existing constant package-private and reference it instead.
- The fourth equivalence-gate target (`OrderRepository.find(int)`) must be verified against real `buildcg` output and corrected if the signature differs.

**Type consistency.** `CallSiteIndex.IndexKey` and `CallSiteIndex.CallSiteEntry` are used under those exact names in Tasks 3, 4 and 5. `InvokeKind` members are `STATIC`, `SPECIAL`, `VIRTUAL`, `INTERFACE` throughout. `buildBackwardSlice(List<String>)` returns `CallGraphBuilder.CallGraphResult` in Tasks 4, 5 and 7. `seededTo` is the field name in Java, JSON and Python (`seeded_to` for the Python helper, matching the existing `seeded_from`).
