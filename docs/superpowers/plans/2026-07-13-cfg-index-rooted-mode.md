# cfg-index Rooted Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `--from` / `--from-method` / `--from-line` to `cfg-index` so it discovers only the methods reachable from an entry point and builds CFGs only for those, emitting the same flat schema.

**Architecture:** Split `ForwardTracer.writeCfgIndex` at a discovery/emit seam. Two discovery strategies feed one shared emit path: the existing whole-program one, and a new lazy iterative DFS that classifies callees on the spot (no `getProjectClasses()`, no `knownSignatures` set). Output schema is unchanged, so `cfg-root` consumes it untouched.

**Tech Stack:** Java 21, SootUp 2.0.0, picocli, JUnit 5, Maven. Bash E2E via `test-fixtures/run-e2e.sh`.

**Spec:** `docs/superpowers/specs/2026-07-13-cfg-index-rooted-mode-design.md`

## Global Constraints

- **No static methods.** Instance methods and dependency injection only. (`SootSignatureParser` in `bytecode-model` uses statics; do not follow that pattern.)
- **`Classification.CYCLE` must never be produced.** Termination comes from the `visited` set. Today's `cfg-index` never emits `cycle`, and six Python consumers (`xtrace_slice.py:104`, `calltree_print.py`, `xtrace_semantic.py:169`, `frames_print.py`, `xtrace_src_flat_paths_assemble.py`) treat a `cycle` child as a leaf and skip it — emitting it would make rooted output diverge from a pruned whole-program index.
- **DFS must be iterative**, not recursive. Legacy call chains are deep; the deleted `discoverDFS` recursed and risked `StackOverflowError`.
- **Output schema is unchanged:** `{"refIndex": {"<sig>": <MethodCfg>, ...}}`, no `trace` key. Only the number of entries differs.
- **Whole-program behaviour must not change.** With no `--from`, the existing code path runs exactly as today.
- Formatter: `google-java-format` (run `mvn spotless:apply` if configured, else match surrounding style).

## File Structure

| File | Responsibility |
|------|----------------|
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CalleeClassifier.java` (**new**) | Decide NORMAL vs FILTERED for one callee signature, and resolve it to a `SootMethod`, without enumerating the project. |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java` (**new**) | Iterative forward DFS from one root; produces `DiscoveryResult` + the `SootMethod` for every discovered signature. |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java` (modify) | Split `writeCfgIndex` into whole-program discovery + shared `emitCfgIndex`. |
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BytecodeTracer.java` (modify) | Widen `resolveMethodByName` / `resolveMethod(class,line)` to public; add `getProjectPrefixes()`. |
| `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java` (modify) | New options, validation, and the rooted branch. |
| `docs/tools/cfg-index.md` (modify) | Document rooted mode. |
| `test-fixtures/tests/test_cfg_index_rooted.sh` (**new**) | E2E: rooted → `cfg-root` gives the same envelope as whole-program → `cfg-root`. |

**Do not touch:** `Classification.java`, `DiscoveryResult.java` (both already have exactly what is needed), `cfg_root.py`, any Python tool.

---

### Task 1: CalleeClassifier

Decides whether a callee gets a CFG, without ever enumerating the project.

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CalleeClassifier.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CalleeClassifierTest.java`

**Interfaces:**
- Consumes: `sootup.java.core.views.JavaView` (from `BytecodeTracer.getView()`), `List<String>` prefixes, `org.mojo.tools.bytecode.Classification`.
- Produces:
  - `CalleeClassifier(JavaView view, List<String> projectPrefixes)`
  - `Optional<SootMethod> resolve(String calleeSig)` — the method, or empty when out-of-prefix / unresolvable / bodiless
  - `Classification classify(String calleeSig)` — `NORMAL` iff `resolve` is present, else `FILTERED`

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CalleeClassifierTest.java`:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class CalleeClassifierTest {

  private static final String PROCESS_ORDER =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";
  private static final String LIBRARY_CALL =
      "<java.lang.String: java.lang.String toUpperCase()>";
  private static final String NO_SUCH_CLASS =
      "<com.example.app.DoesNotExist: void gone()>";
  private static final String NO_SUCH_METHOD =
      "<com.example.app.OrderService: void notARealMethod()>";

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  private CalleeClassifier classifier() {
    return new CalleeClassifier(tracer.getView(), List.of("com.example.app"));
  }

  @Test
  void inProjectMethodWithBodyIsNormal() {
    assertEquals(Classification.NORMAL, classifier().classify(PROCESS_ORDER));
  }

  @Test
  void inProjectMethodResolvesToItsSootMethod() {
    Optional<SootMethod> m = classifier().resolve(PROCESS_ORDER);
    assertTrue(m.isPresent(), "processOrder must resolve");
    assertEquals(PROCESS_ORDER, m.get().getSignature().toString());
  }

  @Test
  void outsidePrefixIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(LIBRARY_CALL));
    assertTrue(classifier().resolve(LIBRARY_CALL).isEmpty());
  }

  @Test
  void unresolvableClassIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(NO_SUCH_CLASS));
  }

  @Test
  void unresolvableMethodIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(NO_SUCH_METHOD));
  }

  @Test
  void malformedSignatureIsFilteredNotThrown() {
    assertEquals(Classification.FILTERED, classifier().classify("not a signature"));
    assertEquals(Classification.FILTERED, classifier().classify(""));
  }

  @Test
  void emptyPrefixListTreatsEverythingResolvableAsInProject() {
    // Whole-program cfg-index with no --prefix indexes every class on the classpath,
    // so the classifier must agree: no prefix means no prefix filter.
    CalleeClassifier noPrefix = new CalleeClassifier(tracer.getView(), List.of());
    assertEquals(Classification.NORMAL, noPrefix.classify(PROCESS_ORDER));
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=CalleeClassifierTest
```

Expected: FAIL — compilation error, `CalleeClassifier` does not exist.

- [ ] **Step 3: Write minimal implementation**

Create `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CalleeClassifier.java`:

```java
package org.mojo.tools.bytecode;

import java.util.List;
import java.util.Optional;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

/**
 * Decides whether a callee should have a CFG built, without enumerating the project.
 *
 * <p>The whole-program path builds a {@code knownSignatures} set by walking every project class and
 * method just to answer this question. A rooted walk does not need the set: it can answer per
 * callee, so nothing whole-program remains in the hot path.
 */
public class CalleeClassifier {

  private final JavaView view;
  private final List<String> projectPrefixes;

  public CalleeClassifier(JavaView view, List<String> projectPrefixes) {
    this.view = view;
    this.projectPrefixes = List.copyOf(projectPrefixes);
  }

  /** Declaring FQCN of a signature like {@code <com.example.Foo: void bar(int)>}; "" if malformed. */
  String declaringClass(String sig) {
    if (sig == null || !sig.startsWith("<")) return "";
    int colon = sig.indexOf(':');
    if (colon < 2) return "";
    return sig.substring(1, colon);
  }

  /**
   * Whether the signature's class is in the project.
   *
   * <p>An empty prefix list means no filter: whole-program cfg-index with no {@code --prefix}
   * indexes every class on the classpath, so the classifier must agree.
   */
  boolean inProject(String sig) {
    String cls = declaringClass(sig);
    if (cls.isEmpty()) return false;
    if (projectPrefixes.isEmpty()) return true;
    return projectPrefixes.stream().anyMatch(cls::startsWith);
  }

  /** The method for this signature, or empty when out-of-prefix, unresolvable, or bodiless. */
  public Optional<SootMethod> resolve(String sig) {
    if (!inProject(sig)) return Optional.empty();
    ClassType type;
    try {
      type = view.getIdentifierFactory().getClassType(declaringClass(sig));
    } catch (RuntimeException e) {
      return Optional.empty();
    }
    Optional<JavaSootClass> cls = view.getClass(type);
    if (cls.isEmpty()) return Optional.empty();
    return cls.get().getMethods().stream()
        .filter(m -> m.getSignature().toString().equals(sig))
        .filter(SootMethod::hasBody)
        .findFirst()
        .map(m -> (SootMethod) m);
  }

  /** NORMAL iff the callee is an in-project method with a body; FILTERED otherwise. */
  public Classification classify(String sig) {
    return resolve(sig).isPresent() ? Classification.NORMAL : Classification.FILTERED;
  }
}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=CalleeClassifierTest
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CalleeClassifier.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CalleeClassifierTest.java
git commit -m "feat(cfg-index): add CalleeClassifier for lazy per-callee classification"
```

---

### Task 2: RootedDiscovery

Iterative forward DFS from one entry point.

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/RootedDiscoveryTest.java`

**Interfaces:**
- Consumes: `CalleeClassifier` (Task 1), `Function<String, List<String>>` callee provider, `DiscoveryResult`, `Classification`.
- Produces:
  - `RootedDiscovery(CalleeClassifier classifier, Function<String, List<String>> calleeProvider)`
  - `record Discovered(DiscoveryResult discovery, Map<String, SootMethod> sigToMethod)`
  - `Discovered discoverFrom(String rootSig, SootMethod rootMethod)`

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/RootedDiscoveryTest.java`:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class RootedDiscoveryTest {

  private static final String CONTROLLER =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";
  private static final String SERVICE =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  private CalleeClassifier classifier() {
    return new CalleeClassifier(tracer.getView(), List.of("com.example.app"));
  }

  private SootMethod method(String sig) {
    Optional<SootMethod> m = classifier().resolve(sig);
    assertTrue(m.isPresent(), "fixture method must resolve: " + sig);
    return m.get();
  }

  /** A callee provider backed by a fixed map — lets us test graph shapes without bytecode. */
  private Function<String, List<String>> providerOf(Map<String, List<String>> edges) {
    return sig -> edges.getOrDefault(sig, List.of());
  }

  @Test
  void rootWithNoCalleesYieldsJustTheRoot() {
    RootedDiscovery d = new RootedDiscovery(classifier(), providerOf(Map.of()));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));
    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    assertEquals(java.util.Set.of(SERVICE), found.sigToMethod().keySet());
  }

  @Test
  void reachableCalleeIsDiscoveredAndClassifiedNormal() {
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(CONTROLLER, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    assertTrue(found.discovery().normalMethods().contains(SERVICE));
    assertTrue(found.sigToMethod().containsKey(SERVICE), "callee must carry its SootMethod");
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL)),
        found.discovery().calleeMap().get(CONTROLLER));
  }

  @Test
  void outOfProjectCalleeIsFilteredAndNotFollowed() {
    String lib = "<java.lang.String: java.lang.String toUpperCase()>";
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(SERVICE, List.of(lib))));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));

    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(lib, Classification.FILTERED)),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void selfRecursionTerminatesAndAppearsOnce() {
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(SERVICE, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));

    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    // The back-edge is a plain ref, NOT a cycle -- see the CYCLE constraint in the plan header.
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL)),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void mutualRecursionTerminatesWithBothAsNormal() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            providerOf(Map.of(CONTROLLER, List.of(SERVICE), SERVICE, List.of(CONTROLLER))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    assertEquals(java.util.Set.of(CONTROLLER, SERVICE), found.discovery().normalMethods());
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(CONTROLLER, Classification.NORMAL)),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void neverEmitsCycleClassification() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            providerOf(Map.of(CONTROLLER, List.of(SERVICE), SERVICE, List.of(CONTROLLER))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    boolean anyCycle =
        found.discovery().calleeMap().values().stream()
            .flatMap(List::stream)
            .anyMatch(e -> e.classification() == Classification.CYCLE);
    assertFalse(anyCycle, "CYCLE must never be produced -- it would break rooted/whole equivalence");
  }

  @Test
  void everyNormalCalleeIsAKeyInTheResult() {
    // The invariant cfg-root relies on: a ref:true child is always present in refIndex.
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(CONTROLLER, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    found.discovery().calleeMap().values().stream()
        .flatMap(List::stream)
        .filter(e -> e.classification() == Classification.NORMAL)
        .forEach(
            e ->
                assertTrue(
                    found.discovery().normalMethods().contains(e.signature()),
                    "NORMAL callee must be discovered: " + e.signature()));
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=RootedDiscoveryTest
```

Expected: FAIL — compilation error, `RootedDiscovery` does not exist.

- [ ] **Step 3: Write minimal implementation**

Create `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java`:

```java
package org.mojo.tools.bytecode;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import sootup.core.model.SootMethod;

/** Discovers the methods reachable from a single entry point, touching nothing else. */
public class RootedDiscovery {

  /** The DFS result, plus the resolved {@link SootMethod} for every discovered signature. */
  public record Discovered(DiscoveryResult discovery, Map<String, SootMethod> sigToMethod) {}

  private final CalleeClassifier classifier;
  private final Function<String, List<String>> calleeProvider;

  public RootedDiscovery(
      CalleeClassifier classifier, Function<String, List<String>> calleeProvider) {
    this.classifier = classifier;
    this.calleeProvider = calleeProvider;
  }

  /**
   * Walk the call graph forward from {@code rootSig}.
   *
   * <p>Iterative, not recursive: legacy call chains run deep and a recursive walk risks
   * StackOverflowError.
   *
   * <p>{@link Classification#CYCLE} is deliberately never produced. Termination comes from the
   * {@code visited} set, not from cycle detection. Whole-program cfg-index never emits {@code
   * cycle} either, so producing it here would make a rooted index differ from a pruned whole-program
   * one -- and several Python consumers treat a {@code cycle} child as a leaf and skip it.
   */
  public Discovered discoverFrom(String rootSig, SootMethod rootMethod) {
    Map<String, SootMethod> sigToMethod = new LinkedHashMap<>();
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap = new LinkedHashMap<>();
    Set<String> visited = new LinkedHashSet<>();

    Deque<String> stack = new ArrayDeque<>();
    sigToMethod.put(rootSig, rootMethod);
    stack.push(rootSig);

    while (!stack.isEmpty()) {
      String sig = stack.pop();
      if (!visited.add(sig)) continue;

      List<DiscoveryResult.CalleeEntry> entries = new ArrayList<>();
      for (String calleeSig : calleeProvider.apply(sig)) {
        Optional<SootMethod> callee = classifier.resolve(calleeSig);
        entries.add(
            new DiscoveryResult.CalleeEntry(
                calleeSig, callee.isPresent() ? Classification.NORMAL : Classification.FILTERED));
        if (callee.isPresent() && !visited.contains(calleeSig)) {
          sigToMethod.put(calleeSig, callee.get());
          stack.push(calleeSig);
        }
      }
      calleeMap.put(sig, entries);
    }

    return new Discovered(new DiscoveryResult(visited, calleeMap), sigToMethod);
  }
}
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=RootedDiscoveryTest
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/RootedDiscoveryTest.java
git commit -m "feat(cfg-index): add iterative RootedDiscovery DFS from an entry point"
```

---

### Task 3: Split ForwardTracer at the discovery/emit seam

Pure refactor. No behaviour change; the whole existing suite is the test.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java` (the `writeCfgIndex` method, currently lines ~178-260)

**Interfaces:**
- Consumes: `DiscoveryResult` (existing).
- Produces:
  - `void emitCfgIndex(DiscoveryResult discovery, Map<String, SootMethod> sigToMethod, Path output) throws IOException` — **new public method**, used by Task 5.
  - `void writeCfgIndex(Map<String, SootMethod> sigToMethod, Function<String, List<String>> calleeProvider, Path output) throws IOException` — **unchanged signature**, now delegates to `emitCfgIndex`.

- [ ] **Step 1: Record the current baseline**

The refactor must not change behaviour, so capture the passing state first.

```bash
cd java && mvn -q -pl bytecode-analysis,bytecode-cli -am test 2>&1 | tail -5
```

Expected: all tests PASS. Note the count.

- [ ] **Step 2: Extract the emit half**

In `ForwardTracer.java`, replace the body of `writeCfgIndex` so that everything from the
`// Pre-load all method bodies...` comment onward moves into a new `emitCfgIndex`, and
`writeCfgIndex` keeps only the whole-program callee-map construction and then delegates.

The result must read exactly like this (the emit body is today's code, moved verbatim):

```java
  /** Whole-program: every method with a body is indexed; every project callee is a ref leaf. */
  public void writeCfgIndex(
      Map<String, SootMethod> sigToMethod,
      Function<String, List<String>> calleeProvider,
      Path output)
      throws IOException {
    Set<String> knownSignatures = sigToMethod.keySet();
    int total = sigToMethod.size();

    log.info("[cfg-index] Building callee map for {} methods...", total);
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap =
        sigToMethod.keySet().stream()
            .collect(
                Collectors.toMap(
                    sig -> sig,
                    sig ->
                        calleeProvider.apply(sig).stream()
                            .map(
                                calleeSig ->
                                    new DiscoveryResult.CalleeEntry(
                                        calleeSig,
                                        knownSignatures.contains(calleeSig)
                                            ? Classification.NORMAL
                                            : Classification.FILTERED))
                            .toList(),
                    (a, b) -> a,
                    LinkedHashMap::new));

    emitCfgIndex(
        new DiscoveryResult(new LinkedHashSet<>(sigToMethod.keySet()), calleeMap),
        sigToMethod,
        output);
  }

  /**
   * Build and stream a CFG for every method in {@code discovery}. Shared by the whole-program and
   * rooted paths -- they differ only in how the DiscoveryResult was produced.
   */
  public void emitCfgIndex(
      DiscoveryResult discovery, Map<String, SootMethod> sigToMethod, Path output)
      throws IOException {
    int total = sigToMethod.size();

    // Pre-load all method bodies in the main thread, so the parallel phase below is purely
    // CPU-bound CFG analysis over already-built bodies.
    //
    // Keep this serial. A parallel pre-load was measured faster (17.0s -> 12.1s on a
    // 15,165-method corpus) but produced output differing from the serial baseline in 10,679 of
    // those methods. SootMethod.getBody() is an unsynchronised per-method memoised Supplier, so
    // concurrent first-touch is not obviously safe, and whether the serial path is even
    // deterministic run-to-run was never established. Do not parallelise this without settling
    // that first.
    log.info("[cfg-index] Pre-loading {} method bodies...", total);
    long t0 = System.currentTimeMillis();
    sigToMethod.values().forEach(SootMethod::getBody);
    log.info(
        "[cfg-index] Pre-load done in {}s",
        String.format("%.1f", (System.currentTimeMillis() - t0) / 1000.0));

    int nThreads = Runtime.getRuntime().availableProcessors();
    log.info(
        "[cfg-index] Building and streaming CFG bodies for {} methods ({} threads)...",
        total,
        nThreads);
    long t1 = System.currentTimeMillis();

    // Submit all buildMethodCFG calls in sig order; drain in the same order so output is
    // deterministic and the JsonGenerator (not thread-safe) is always written from this thread.
    ExecutorService pool = Executors.newFixedThreadPool(nThreads);
    List<Map.Entry<String, Future<MethodCfg>>> futures = new ArrayList<>(total);
    for (String sig : sigToMethod.keySet()) {
      futures.add(Map.entry(sig, pool.submit(() -> buildMethodCFG(sig, sigToMethod, discovery))));
    }
    pool.shutdown();

    ObjectMapper om = new ObjectMapper();
    int count = 0;
    try (JsonGenerator gen =
        om.createGenerator(output.toFile(), com.fasterxml.jackson.core.JsonEncoding.UTF8)) {
      gen.writeStartObject();
      gen.writeObjectFieldStart("refIndex");
      for (Map.Entry<String, Future<MethodCfg>> entry : futures) {
        count++;
        if (count % 50 == 0 || count == total) {
          log.info(
              "[cfg-index]   {}/{} ({}%)",
              count, total, String.format("%.0f", 100.0 * count / total));
        }
        gen.writeObjectField(entry.getKey(), entry.getValue().get());
      }
      gen.writeEndObject();
      gen.writeEndObject();
    } catch (InterruptedException | ExecutionException e) {
      throw new IOException("CFG build failed: " + e.getMessage(), e);
    }
    log.info(
        "[cfg-index] CFG build+stream done in {}s. {} methods written to {}",
        String.format("%.1f", (System.currentTimeMillis() - t1) / 1000.0),
        count,
        output);
  }
```

> **Note:** the pre-load comment is **rewritten**, not preserved. The original claimed body parsing
> is "synchronized inside JavaView"; `SootMethod.getBody()` is in fact an unsynchronised per-method
> memoised `Supplier`, so that reason was wrong. The serial pre-load stays (parallelising it changed
> output), but the comment now states what is actually known. This is the only intentional
> non-mechanical change in this task — behaviour is unchanged.

- [ ] **Step 3: Run the full suite to verify nothing changed**

```bash
cd java && mvn -q -pl bytecode-analysis,bytecode-cli -am test 2>&1 | tail -5
```

Expected: PASS, same count as Step 1.

- [ ] **Step 4: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java
git commit -m "refactor(cfg-index): split writeCfgIndex into discovery and shared emit"
```

---

### Task 4: Public accessors on BytecodeTracer

`CfgIndexCommand` lives in a different package, so root resolution needs public entry points.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BytecodeTracer.java:107-113` and the field block

**Interfaces:**
- Produces:
  - `public SootMethod resolveMethodByName(String className, String methodName)` (was package-private)
  - `public SootMethod resolveMethod(String className, int line)` (was package-private)
  - `public List<String> getProjectPrefixes()` (new)

`resolveMethodByName` already throws on class-not-found, method-not-found, **and ambiguity** (listing each overload with its line, and telling the user to `Use --from-line to disambiguate.`). No new logic is needed — only visibility.

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerRootAccessTest.java`:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class BytecodeTracerRootAccessTest {

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  @Test
  void exposesProjectPrefixes() {
    assertEquals(List.of("com.example.app"), tracer.getProjectPrefixes());
  }

  @Test
  void resolvesRootMethodByName() {
    SootMethod m = tracer.resolveMethodByName("com.example.app.OrderService", "processOrder");
    assertEquals(
        "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        m.getSignature().toString());
  }

  @Test
  void unknownClassThrows() {
    RuntimeException e =
        assertThrows(
            RuntimeException.class,
            () -> tracer.resolveMethodByName("com.example.app.Nope", "whatever"));
    assertTrue(e.getMessage().contains("Class not found"), e.getMessage());
  }

  @Test
  void unknownMethodThrows() {
    RuntimeException e =
        assertThrows(
            RuntimeException.class,
            () -> tracer.resolveMethodByName("com.example.app.OrderService", "nope"));
    assertTrue(e.getMessage().contains("No method named"), e.getMessage());
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=BytecodeTracerRootAccessTest
```

Expected: FAIL — `getProjectPrefixes()` does not exist; `resolveMethodByName` is not visible.

- [ ] **Step 3: Widen visibility and add the accessor**

In `BytecodeTracer.java`, change these two declarations from package-private to `public`:

```java
  public SootMethod resolveMethodByName(String className, String methodName) {
    return methodResolver.resolveByName(className, methodName);
  }

  public SootMethod resolveMethod(String className, int line) {
    return methodResolver.resolveByLine(className, line);
  }
```

And add this accessor next to `getClasspath()`:

```java
  public List<String> getProjectPrefixes() {
    return projectPrefixes;
  }
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd java && mvn -q -pl bytecode-analysis -am test -Dtest=BytecodeTracerRootAccessTest
```

Expected: PASS, 4 tests.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BytecodeTracer.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerRootAccessTest.java
git commit -m "feat(cfg-index): expose root resolution and prefixes on BytecodeTracer"
```

---

### Task 5: Wire rooted mode into CfgIndexCommand

**Files:**
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java`
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java` (append)

**Interfaces:**
- Consumes: `CalleeClassifier` (Task 1), `RootedDiscovery` + `Discovered` (Task 2), `ForwardTracer.emitCfgIndex` (Task 3), `BytecodeTracer.resolveMethodByName` / `resolveMethod(class,line)` / `getProjectPrefixes` (Task 4).

**This task carries the correctness gate:** rooted output must equal the reachable subset of whole-program output, exactly.

- [ ] **Step 1: Write the failing tests**

Append to `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java`
(inside the existing class; it already has `fixtureClasses()`, `outputDir`, and `ORDER_SERVICE_SIG`):

```java
  private static final String CONTROLLER_CLASS = "com.example.app.OrderController";
  private static final String CONTROLLER_METHOD = "handleGet";

  private int runCfgIndex(Path out, String... extra) {
    List<String> args =
        new java.util.ArrayList<>(
            List.of(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--cfg-output",
                out.toString()));
    args.addAll(List.of(extra));
    return new CommandLine(new CLI()).execute(args.toArray(new String[0]));
  }

  @SuppressWarnings("unchecked")
  private Map<String, Map<String, Object>> refIndexOf(Path json) throws Exception {
    Map<String, Object> root = new ObjectMapper().readValue(json.toFile(), Map.class);
    return (Map<String, Map<String, Object>>) root.get("refIndex");
  }

  /** Replicates cfg-root's DFS: follow children with ref == true. */
  @SuppressWarnings("unchecked")
  private java.util.Set<String> reachableFrom(
      String rootSig, Map<String, Map<String, Object>> index) {
    java.util.Set<String> seen = new java.util.LinkedHashSet<>();
    java.util.Deque<String> stack = new java.util.ArrayDeque<>();
    stack.push(rootSig);
    while (!stack.isEmpty()) {
      String sig = stack.pop();
      if (!seen.add(sig)) continue;
      Map<String, Object> entry = index.get(sig);
      if (entry == null) continue;
      List<Map<String, Object>> children =
          (List<Map<String, Object>>) entry.getOrDefault("children", List.of());
      for (Map<String, Object> child : children) {
        if (Boolean.TRUE.equals(child.get("ref"))) {
          String s = (String) child.get("methodSignature");
          if (s != null && !seen.contains(s)) stack.push(s);
        }
      }
    }
    return seen;
  }

  @Test
  void rootedIndexEqualsReachableSubsetOfWholeProgram() throws Exception {
    Path whole = outputDir.resolve("whole.json");
    Path rooted = outputDir.resolve("rooted.json");

    assertEquals(0, runCfgIndex(whole));
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Map<String, Object>> wholeIdx = refIndexOf(whole);
    Map<String, Map<String, Object>> rootedIdx = refIndexOf(rooted);

    String rootSig =
        wholeIdx.keySet().stream()
            .filter(s -> s.startsWith("<" + CONTROLLER_CLASS + ":"))
            .filter(s -> s.contains(" " + CONTROLLER_METHOD + "("))
            .findFirst()
            .orElseThrow(() -> new AssertionError("root not found in whole-program index"));

    java.util.Set<String> expected = reachableFrom(rootSig, wholeIdx);

    assertEquals(expected, rootedIdx.keySet(), "rooted index must be exactly the reachable set");
    for (String sig : expected) {
      assertEquals(wholeIdx.get(sig), rootedIdx.get(sig), "CFG must be identical for " + sig);
    }
  }

  @Test
  void rootedIndexIsSmallerThanWholeProgram() throws Exception {
    Path whole = outputDir.resolve("w2.json");
    Path rooted = outputDir.resolve("r2.json");
    assertEquals(0, runCfgIndex(whole));
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));
    assertTrue(
        refIndexOf(rooted).size() < refIndexOf(whole).size(),
        "the whole point is to build fewer methods");
  }

  @Test
  void rootedIndexHasNoTraceKeyAndNoCycleFlag() throws Exception {
    Path rooted = outputDir.resolve("r3.json");
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Object> root =
        new ObjectMapper().readValue(rooted.toFile(), Map.class);
    assertFalse(root.containsKey("trace"), "schema must match whole-program: no trace key");
    assertFalse(
        new String(java.nio.file.Files.readAllBytes(rooted)).contains("\"cycle\""),
        "CYCLE must never be emitted");
  }

  @Test
  void fromLineSelectsTheSameRootAsFromMethod() throws Exception {
    Path byMethod = outputDir.resolve("bm.json");
    assertEquals(
        0, runCfgIndex(byMethod, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Map<String, Object>> idx = refIndexOf(byMethod);
    String rootSig =
        idx.keySet().stream()
            .filter(s -> s.startsWith("<" + CONTROLLER_CLASS + ":"))
            .findFirst()
            .orElseThrow();
    int line = (Integer) idx.get(rootSig).get("lineStart");

    Path byLine = outputDir.resolve("bl.json");
    assertEquals(0, runCfgIndex(byLine, "--from", CONTROLLER_CLASS, "--from-line", String.valueOf(line)));
    assertEquals(refIndexOf(byMethod).keySet(), refIndexOf(byLine).keySet());
  }

  @Test
  void fromMethodWithoutFromIsRejected() {
    Path out = outputDir.resolve("bad1.json");
    assertNotEquals(0, runCfgIndex(out, "--from-method", "handleGet"));
  }

  @Test
  void fromWithBothMethodAndLineIsRejected() {
    Path out = outputDir.resolve("bad2.json");
    assertNotEquals(
        0,
        runCfgIndex(out, "--from", CONTROLLER_CLASS, "--from-method", "handleGet", "--from-line", "5"));
  }

  @Test
  void fromWithNeitherMethodNorLineIsRejected() {
    Path out = outputDir.resolve("bad3.json");
    assertNotEquals(0, runCfgIndex(out, "--from", CONTROLLER_CLASS));
  }

  @Test
  void unknownRootClassFails() {
    Path out = outputDir.resolve("bad4.json");
    assertNotEquals(
        0, runCfgIndex(out, "--from", "com.example.app.NoSuchClass", "--from-method", "x"));
  }
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd java && mvn -q -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest
```

Expected: FAIL — `--from` is not a known option (picocli rejects it, exit code != 0, so the *negative* tests may pass by accident, but `rootedIndexEqualsReachableSubsetOfWholeProgram` must FAIL).

- [ ] **Step 3: Add the options, validation, and the rooted branch**

Rewrite `CfgIndexCommand.java`:

```java
package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.CalleeClassifier;
import org.mojo.tools.bytecode.ForwardTracer;
import org.mojo.tools.bytecode.RootedDiscovery;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

@Command(
    name = "cfg-index",
    mixinStandardHelpOptions = true,
    description = {
      "CFG index — dumps a full MethodCFG for every indexed method.",
      "",
      "Without --from: whole-program. Every method with a body is included.",
      "With --from: rooted. Only methods reachable from the entry point are",
      "  discovered and built, which is dramatically cheaper on a large codebase.",
      "",
      "Callees in the project are marked as ref leaves; callees outside the",
      "project are marked as filtered leaves. The schema is identical either way.",
      "",
      "Output envelope: {\"refIndex\": {\"<sig>\": <body>, ...}}",
      "  No 'trace' key is emitted.",
    })
class CfgIndexCommand extends BaseCommand {

  @Option(
      names = "--call-graph",
      description =
          "Path to call graph JSON file. When omitted, callees are computed on-demand from"
              + " bytecode (includes library calls, producing filtered leaves for them).")
  Path callGraphFile;

  @Option(names = "--cfg-output", required = true, description = "Write CFG index JSON here")
  Path cfgOutput;

  @Option(
      names = "--from",
      description =
          "Entry-point class (FQCN). When omitted, the whole program is indexed."
              + " Requires exactly one of --from-method or --from-line.")
  String fromClass;

  @Option(
      names = "--from-method",
      description = "Entry-point method name. Requires --from. Exclusive with --from-line.")
  String fromMethod;

  @Option(
      names = "--from-line",
      description =
          "Any source line within the entry-point method. Requires --from."
              + " Exclusive with --from-method.")
  Integer fromLine;

  @Override
  public void run() {
    try {
      validateRootOptions();
      long startMs = System.currentTimeMillis();

      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefixes, callGraphFile);
      ForwardTracer forwardTracer = new ForwardTracer(tracer);
      Function<String, List<String>> calleeProvider = forwardTracer.buildCalleeProvider();

      if (isRooted()) {
        runRooted(tracer, forwardTracer, calleeProvider);
      } else {
        runWholeProgram(tracer, forwardTracer, calleeProvider);
      }

      long elapsed = (System.currentTimeMillis() - startMs) / 1000;
      System.err.println("[cfg-index] Total time: " + elapsed + "s");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private boolean isRooted() {
    return fromClass != null && !fromClass.isBlank();
  }

  private void validateRootOptions() {
    if (!isRooted()) {
      if (fromMethod != null || fromLine != null) {
        throw new IllegalArgumentException("--from-method and --from-line require --from");
      }
      return;
    }
    boolean hasMethod = fromMethod != null && !fromMethod.isBlank();
    boolean hasLine = fromLine != null;
    if (hasMethod == hasLine) {
      throw new IllegalArgumentException(
          "--from requires exactly one of --from-method or --from-line");
    }
  }

  private void runWholeProgram(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<String>> calleeProvider)
      throws Exception {
    System.err.println("[cfg-index] Loading project classes...");
    Map<String, SootMethod> sigToMethod = indexProjectMethods(tracer);
    System.err.println("[cfg-index] Found " + sigToMethod.size() + " methods with bodies");
    forwardTracer.writeCfgIndex(sigToMethod, calleeProvider, cfgOutput);
  }

  private void runRooted(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<String>> calleeProvider)
      throws Exception {
    SootMethod root =
        fromMethod != null && !fromMethod.isBlank()
            ? tracer.resolveMethodByName(fromClass, fromMethod)
            : tracer.resolveMethod(fromClass, fromLine);
    String rootSig = root.getSignature().toString();
    System.err.println("[cfg-index] Root: " + rootSig);

    CalleeClassifier classifier =
        new CalleeClassifier(tracer.getView(), tracer.getProjectPrefixes());
    RootedDiscovery discovery = new RootedDiscovery(classifier, calleeProvider);
    RootedDiscovery.Discovered found = discovery.discoverFrom(rootSig, root);

    System.err.println(
        "[cfg-index] Reachable from root: " + found.sigToMethod().size() + " methods");
    forwardTracer.emitCfgIndex(found.discovery(), found.sigToMethod(), cfgOutput);
  }

  private Map<String, SootMethod> indexProjectMethods(BytecodeTracer tracer) {
    return tracer.getProjectClasses().stream()
        .flatMap(cls -> cls.getMethods().stream())
        .filter(SootMethod::hasBody)
        .collect(
            Collectors.toMap(
                m -> m.getSignature().toString(), m -> m, (a, b) -> a, LinkedHashMap::new));
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd java && mvn -q -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest
```

Expected: PASS — all existing tests plus the 8 new ones.

- [ ] **Step 5: Run the whole Java suite (no regressions)**

```bash
cd java && mvn -q test 2>&1 | tail -5
```

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java \
        java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java
git commit -m "feat(cfg-index): add rooted mode (--from/--from-method/--from-line)"
```

---

### Task 6: E2E test and docs

**Files:**
- Create: `test-fixtures/tests/test_cfg_index_rooted.sh`
- Modify: `docs/tools/cfg-index.md`

**Interfaces:**
- Consumes: the `cfg-index` CLI from Task 5; `setup`, `assert_json_contains`, `report` from `test-fixtures/lib-test.sh`.

- [ ] **Step 1: Write the failing E2E test**

Create `test-fixtures/tests/test_cfg_index_rooted.sh` (make it executable):

```bash
#!/usr/bin/env bash
# Test: rooted cfg-index yields exactly the reachable subset of the whole-program index,
# and feeds cfg-root identically.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-index rooted mode"

ROOTED="$OUT/cfg-index-rooted.json"

# $B is defined by lib-test.sh as:
#     scripts/bytecode.sh --prefix com.example. $CP
# so it already carries the prefix and classpath.
#
# --call-graph is REQUIRED here: setup() builds the shared whole-program
# $OUT/cfg-index.json WITH --call-graph, and the callee provider determines which
# callees exist (call graph = CHA-resolved virtual dispatch; on-demand = declared
# invoke targets only). Both indexes must use the same provider or the equivalence
# assertion below fails for the wrong reason.
$B cfg-index \
    --call-graph "$OUT/callgraph.json" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    --cfg-output "$ROOTED" 2>/dev/null

assert_json_contains "$ROOTED" \
    '.refIndex | length > 0' \
    "rooted index has a non-empty refIndex"

assert_json_contains "$ROOTED" \
    'has("trace") | not' \
    "rooted index has no trace key (same schema as whole-program)"

assert_json_contains "$ROOTED" \
    '[.refIndex[].children[]? | select(.cycle == true)] | length == 0' \
    "rooted index never emits cycle"

# Strictly smaller than the whole-program index built by setup()
WHOLE_N=$(jq '.refIndex | length' "$OUT/cfg-index.json")
ROOTED_N=$(jq '.refIndex | length' "$ROOTED")
if [ "$ROOTED_N" -lt "$WHOLE_N" ]; then
    pass "rooted index ($ROOTED_N) is smaller than whole-program ($WHOLE_N)"
else
    fail "rooted index is not smaller" "rooted=$ROOTED_N whole=$WHOLE_N"
fi

# Every ref:true child must be a key in refIndex (the invariant cfg-root relies on)
assert_json_contains "$ROOTED" \
    '. as $d | [.refIndex[].children[]? | select(.ref == true) | .methodSignature]
       | all(. as $s | $d.refIndex | has($s))' \
    "every ref:true child is a key in refIndex"

# The rooted index must equal the reachable subset of the whole-program index
jq -S '.refIndex' "$ROOTED" > "$OUT/rooted-only.json"
jq -S --slurpfile r "$ROOTED" '
    .refIndex as $whole
    | ($r[0].refIndex | keys) as $keys
    | reduce $keys[] as $k ({}; . + {($k): $whole[$k]})
' "$OUT/cfg-index.json" > "$OUT/whole-subset.json"

if diff -q "$OUT/rooted-only.json" "$OUT/whole-subset.json" >/dev/null; then
    pass "rooted index equals the reachable subset of the whole-program index"
else
    fail "rooted index differs from the whole-program subset" \
         "$(diff "$OUT/rooted-only.json" "$OUT/whole-subset.json" | head -5)"
fi

# It must still feed cfg-root
$UV cfg-root \
    --input "$ROOTED" \
    --from com.example.app.OrderController \
    --from-method handleGet \
    --output "$OUT/rooted-env.json" 2>/dev/null

assert_json_contains "$OUT/rooted-env.json" \
    '(has("trace") and has("refIndex"))' \
    "cfg-root consumes the rooted index unchanged"

report
```

```bash
chmod +x test-fixtures/tests/test_cfg_index_rooted.sh
```

- [ ] **Step 2: Run it and confirm it passes**

```bash
./test-fixtures/tests/test_cfg_index_rooted.sh
```

Expected: all assertions PASS.

Variables come from `test-fixtures/lib-test.sh` and are already defined by `setup`:
`B` (the `bytecode` CLI, pre-loaded with `--prefix com.example.` and `$CP`), `UV` (the Python
tools), `OUT` (scratch dir, already holding `callgraph.json` and the whole-program
`cfg-index.json`), plus the `pass` / `fail` / `assert_json_contains` / `report` helpers.

- [ ] **Step 3: Run the full E2E suite (no regressions)**

```bash
./test-fixtures/run-e2e.sh 2>&1 | tail -10
```

Expected: all tests PASS, including the new one.

- [ ] **Step 4: Document rooted mode**

In `docs/tools/cfg-index.md`, add the three options to the options table:

```markdown
| `--from <fqcn>` | no | Entry-point class. When omitted, the whole program is indexed. Requires exactly one of `--from-method` / `--from-line`. |
| `--from-method <name>` | no | Entry-point method name. Requires `--from`. Exclusive with `--from-line`. Fails, listing candidates, if the name is overloaded. |
| `--from-line <n>` | no | Any source line **within** the entry-point method. Requires `--from`. Exclusive with `--from-method`. |
```

And add this section before the Notes section:

```markdown
## Rooted mode

With `--from`, `cfg-index` discovers only the methods reachable from an entry point and builds
CFGs only for those. The output schema is **identical** — `{"refIndex": {...}}`, no `trace` key —
so `cfg-root` consumes it unchanged.

```bash
bytecode --prefix com.example. build/classes cfg-index \
    --from com.example.OrderService --from-method processOrder \
    --cfg-output rooted.json

cfg-root --input rooted.json --from com.example.OrderService \
    --from-method processOrder --output envelope.json
```

Whole-program `cfg-index` spends most of its time building method bodies, and a single root
typically needs a tiny fraction of them: measured on a 15,165-method corpus, the mean root reached
0.26% of the program and the worst reached 17.9%. Rooted mode is the right tool for "one method out
of a large codebase"; whole-program mode is still right when you will query many roots, since its
cost is amortised across all of them.
```

- [ ] **Step 5: Commit**

```bash
git add test-fixtures/tests/test_cfg_index_rooted.sh docs/tools/cfg-index.md
git commit -m "test(cfg-index): E2E for rooted mode; document --from options"
```

---

## Verification

```bash
# Java unit + integration
cd java && mvn -q test

# E2E
./test-fixtures/run-e2e.sh

# Manual smoke: rooted is dramatically smaller and faster on a real corpus
JAR=~/.m2/repository/eclipse/jdtcore/3.1.0/jdtcore-3.1.0.jar
time ./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" cfg-index --cfg-output /tmp/whole.json
time ./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" cfg-index \
     --from org.eclipse.jdt.internal.formatter.Scribe --from-method consumeNextToken \
     --cfg-output /tmp/rooted.json
jq '.refIndex | length' /tmp/whole.json /tmp/rooted.json
```

Expect the whole-program run at ~17s / 15,165 methods, and the rooted run at a small fraction of
both.
