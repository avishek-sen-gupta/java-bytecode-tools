# CHA Call Graph Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the hand-rolled CHA call graph builder in `CallGraphBuilder.java` with SootUp's `ClassHierarchyAnalysisAlgorithm`, deleting ~245 lines of custom algorithm code while keeping all E2E tests green.

**Architecture:** `buildCallGraph()` is split into two steps: (1) run `ClassHierarchyAnalysisAlgorithm` with all body-having non-abstract project methods as entry points to get the `callees` graph, then (2) a parallel body scan to extract `callsites` and `methodLines`. Bridge collapse is unchanged. No fixture classes need modification — CHA includes all subtypes regardless of instantiation, so no `new` expressions are required in the test fixtures.

**Tech Stack:** Java 21, SootUp 2.0.0 (`sootup.callgraph.ClassHierarchyAnalysisAlgorithm`, `sootup.callgraph.CallGraph`), JUnit 5, Maven.

---

## File Structure

| File | Change |
|------|--------|
| `java/pom.xml` | Already updated — `sootup.callgraph` added to `dependencyManagement` |
| `java/bytecode-analysis/pom.xml` | Already updated — explicit `sootup.callgraph` dependency added |
| `java/bytecode-analysis/src/main/java/tools/bytecode/CallGraphBuilder.java` | **Replace** `buildCallGraph()` body; delete `buildMethodIndex()`, `buildIfaceMap()`, `collectTransitiveSuperInterfaces()`, `resolveWithInheritance()`, `IndexResult`, `IfaceResult` records; add `buildChaGraph()`, `scanBodyExtras()`, `BodyExtras` record; keep `collapseBridgeMethods()`, `collapseCallsiteBridges()`, `CallGraphResult`, `MethodLineRange` unchanged |

---

### Task 1: Commit pom and spec changes already in the working tree

**Files:**
- Modify: `java/pom.xml` (already changed)
- Modify: `java/bytecode-analysis/pom.xml` (already changed)
- Modify: `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md` (already written)

- [ ] **Step 1: Verify the working tree has the expected changes**

```bash
git diff --stat
```

Expected: changes to `java/pom.xml`, `java/bytecode-analysis/pom.xml`, and a new file `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md`.

- [ ] **Step 2: Commit**

```bash
git add java/pom.xml java/bytecode-analysis/pom.xml docs/superpowers/specs/2026-05-26-rta-callgraph-design.md docs/superpowers/plans/2026-05-26-rta-callgraph.md
git commit -m "chore: add explicit sootup.callgraph dependency and CHA design spec + plan"
```

---

### Task 2: Replace CallGraphBuilder with CHA implementation

This is the only code change. We rewrite `CallGraphBuilder.java` top-to-bottom.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/CallGraphBuilder.java`

- [ ] **Step 1: Run the existing unit tests to establish a green baseline**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=CallGraphBuilderTest -q
```

Expected: all tests pass.

- [ ] **Step 2: Replace CallGraphBuilder.java with the new CHA implementation**

Write the entire file (the two `collapse*` methods and the two public records are preserved verbatim):

```java
// java/bytecode-analysis/src/main/java/tools/bytecode/CallGraphBuilder.java
package tools.bytecode;

import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.callgraph.CallGraph;
import sootup.callgraph.ClassHierarchyAnalysisAlgorithm;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Builds a whole-program call graph from compiled .class files using SootUp's
 * Class Hierarchy Analysis algorithm. All non-abstract, body-having project methods are
 * used as entry points, giving whole-program coverage. For every virtual or interface
 * call, all known subtypes are included as targets regardless of instantiation —
 * correct for DI-heavy codebases where objects are rarely created with {@code new}.
 *
 * <p>Step 1 runs CHA to produce the caller→callee graph.
 * Step 2 scans method bodies in parallel to extract callsite line numbers and
 * per-method line ranges.
 * Step 3 collapses compiler-generated bridge methods out of both outputs.
 */
public class CallGraphBuilder {

  private static final Logger log = LoggerFactory.getLogger(CallGraphBuilder.class);
  private static final int PHASE_PARALLELISM = Runtime.getRuntime().availableProcessors() * 2;

  private final BytecodeTracer tracer;
  private final StmtAnalyzer stmtAnalyzer;

  public CallGraphBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.stmtAnalyzer = tracer != null ? tracer.getStmtAnalyzer() : new StmtAnalyzer();
  }

  public record MethodLineRange(int lineStart, int lineEnd) {}

  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, Integer>> callsites,
      Map<String, MethodLineRange> methodLines) {}

  private record BodyExtras(
      Map<String, Map<String, Integer>> callsites,
      Map<String, MethodLineRange> methodLines,
      Set<String> bridgeSigs) {}

  public CallGraphResult buildCallGraph() {
    long totalStart = System.currentTimeMillis();
    log.info("[buildcg] Loading project classes...");
    List<JavaSootClass> projectClasses = tracer.getProjectClasses();
    log.info("[buildcg] Loaded {} classes.", projectClasses.size());

    Map<String, List<String>> rawGraph = buildChaGraph(projectClasses);
    BodyExtras extras = scanBodyExtras(projectClasses);

    log.info("[buildcg] Collapsing {} bridge method(s)...", extras.bridgeSigs().size());
    Map<String, List<String>> graph = collapseBridgeMethods(rawGraph, extras.bridgeSigs());
    Map<String, Map<String, Integer>> callsites =
        collapseCallsiteBridges(extras.callsites(), extras.bridgeSigs(), rawGraph);

    int edges = graph.values().stream().mapToInt(List::size).sum();
    log.info(
        "[buildcg] Complete: {} callers, {} edges. Total: {}",
        graph.size(), edges, elapsedSecs(totalStart));
    return new CallGraphResult(
        graph,
        Collections.unmodifiableMap(callsites),
        Collections.unmodifiableMap(extras.methodLines()));
  }

  /**
   * Step 1: Run SootUp CHA with all non-abstract project methods as entry points.
   * Translates the resulting CallGraph to a Map<callerSig, List<calleeSig>>,
   * filtering both sides to project methods only.
   */
  private Map<String, List<String>> buildChaGraph(List<JavaSootClass> projectClasses) {
    Set<String> projectSigs =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(SootMethod::hasBody)
            .map(m -> m.getSignature().toString())
            .collect(Collectors.toSet());

    List<MethodSignature> entryPoints =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(m -> m.hasBody() && !m.isAbstract())
            .map(SootMethod::getSignature)
            .collect(Collectors.toList());

    log.info("[buildcg] Running CHA with {} entry points...", entryPoints.size());
    CallGraph cg = new ClassHierarchyAnalysisAlgorithm(tracer.getView()).initialize(entryPoints);
    log.info(
        "[buildcg] CHA complete: {} methods, {} edges",
        cg.getMethodSignatures().size(),
        cg.callCount());

    Map<String, List<String>> result = new LinkedHashMap<>();
    for (MethodSignature callerSig : cg.getMethodSignatures()) {
      String callerStr = callerSig.toString();
      if (!projectSigs.contains(callerStr)) continue;
      List<String> callees =
          cg.callsFrom(callerSig).stream()
              .map(call -> call.getTargetMethodSignature().toString())
              .filter(projectSigs::contains)
              .distinct()
              .collect(Collectors.toList());
      if (!callees.isEmpty()) {
        result.put(callerStr, callees);
      }
    }
    return result;
  }

  /**
   * Step 2: Parallel body scan over all project methods to extract callsite line numbers
   * and per-method source line ranges. Also identifies bridge methods for Step 3.
   */
  private BodyExtras scanBodyExtras(List<JavaSootClass> projectClasses) {
    Map<String, Map<String, Integer>> callsites = new ConcurrentHashMap<>();
    Map<String, MethodLineRange> methodLines = new ConcurrentHashMap<>();
    Set<String> bridgeSigs = ConcurrentHashMap.newKeySet();

    ForkJoinPool pool = new ForkJoinPool(PHASE_PARALLELISM);
    try {
      pool
          .submit(
              () ->
                  projectClasses
                      .parallelStream()
                      .forEach(
                          cls -> {
                            for (SootMethod method : cls.getMethods()) {
                              if (!method.hasBody()) continue;
                              String mSig = method.getSignature().toString();
                              Body body = method.getBody();
                              List<Stmt> stmts =
                                  new ArrayList<>(body.getStmtGraph().getNodes());

                              int minL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .filter(l -> l > 0)
                                      .min()
                                      .orElse(-1);
                              int maxL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .max()
                                      .orElse(-1);
                              if (minL > 0 && maxL > 0) {
                                methodLines.put(mSig, new MethodLineRange(minL, maxL));
                              }

                              if (MethodModifier.isBridge(method.getModifiers())) {
                                bridgeSigs.add(mSig);
                              }

                              for (Stmt stmt : stmts) {
                                Optional<AbstractInvokeExpr> invokeOpt =
                                    stmtAnalyzer.extractInvoke(stmt);
                                if (invokeOpt.isEmpty()) continue;
                                int line = stmtAnalyzer.stmtLine(stmt);
                                if (line <= 0) continue;
                                String calleeSig =
                                    invokeOpt.get().getMethodSignature().toString();
                                callsites
                                    .computeIfAbsent(mSig, k -> new ConcurrentHashMap<>())
                                    .putIfAbsent(calleeSig, line);
                              }
                            }
                          }))
          .join();
    } finally {
      pool.shutdown();
    }
    return new BodyExtras(callsites, methodLines, bridgeSigs);
  }

  private String elapsedSecs(long startMs) {
    return String.format("%.1fs", (System.currentTimeMillis() - startMs) / 1000.0);
  }

  /**
   * Removes compiler-generated bridge methods from the call graph and redirects their callers to
   * the real target methods. Bridge sigs are identified by the caller (via {@code ACC_BRIDGE}).
   */
  Map<String, List<String>> collapseBridgeMethods(
      Map<String, List<String>> graph, Set<String> bridgeSigs) {
    if (bridgeSigs.isEmpty()) return graph;

    Map<String, List<String>> result = new LinkedHashMap<>();
    for (var entry : graph.entrySet()) {
      if (bridgeSigs.contains(entry.getKey())) continue;

      List<String> redirected =
          entry.getValue().stream()
              .flatMap(
                  callee ->
                      bridgeSigs.contains(callee)
                          ? graph.getOrDefault(callee, List.of()).stream()
                              .filter(c -> !c.equals(callee))
                          : java.util.stream.Stream.of(callee))
              .distinct()
              .collect(Collectors.toList());

      result.put(entry.getKey(), redirected);
    }

    log.info("Collapsed {} bridge method(s).", bridgeSigs.size());
    return result;
  }

  /**
   * Redirects callsite entries whose callee is a bridge method to the real target(s), preserving
   * the original callsite line number. Bridge caller entries are removed.
   */
  Map<String, Map<String, Integer>> collapseCallsiteBridges(
      Map<String, Map<String, Integer>> callsites,
      Set<String> bridgeSigs,
      Map<String, List<String>> rawGraph) {
    if (bridgeSigs.isEmpty()) return callsites;
    Map<String, Map<String, Integer>> result = new LinkedHashMap<>();
    for (var outer : callsites.entrySet()) {
      String callerSig = outer.getKey();
      if (bridgeSigs.contains(callerSig)) continue;
      Map<String, Integer> redirected = new LinkedHashMap<>();
      for (var inner : outer.getValue().entrySet()) {
        String calleeSig = inner.getKey();
        int line = inner.getValue();
        if (bridgeSigs.contains(calleeSig)) {
          for (String real : rawGraph.getOrDefault(calleeSig, List.of())) {
            if (!real.equals(calleeSig)) redirected.putIfAbsent(real, line);
          }
        } else {
          redirected.putIfAbsent(calleeSig, line);
        }
      }
      if (!redirected.isEmpty()) result.put(callerSig, redirected);
    }
    return result;
  }
}
```

- [ ] **Step 3: Run unit tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=CallGraphBuilderTest,CollapseBridgeMethodsTest,MethodLinesCollectionTest -q
```

Expected: all tests pass.

- [ ] **Step 4: Run full Java test suite**

```bash
cd java && mvn test -q
```

Expected: BUILD SUCCESS.

- [ ] **Step 5: Run E2E tests**

```bash
cd test-fixtures && bash run-e2e.sh
```

Expected: all E2E tests pass with 0 failures.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/CallGraphBuilder.java
git commit -m "feat: replace hand-rolled CHA call graph with SootUp ClassHierarchyAnalysisAlgorithm

Deletes the four-phase custom algorithm (~245 lines). The new implementation
runs ClassHierarchyAnalysisAlgorithm with all project methods as entry points
for whole-program coverage, then does a single parallel body scan for callsites
and methodLines. Output contract (CallGraphResult) and JSON format unchanged.

CHA is used rather than RTA because J2EE codebases rely on DI frameworks
(Spring, CDI) where business objects are rarely created with new expressions."
```

---

## Self-Review

**Spec coverage:**
- ✅ CHA with all non-abstract project methods as entry points → `buildChaGraph()`
- ✅ Body scan for `callsites` and `methodLines` → `scanBodyExtras()`
- ✅ Bridge collapse unchanged → kept verbatim
- ✅ `CallGraphResult` and `MethodLineRange` records unchanged
- ✅ Explicit `sootup.callgraph` dep → Task 1
- ✅ No fixture changes needed (CHA includes all subtypes regardless of instantiation)
- ✅ E2E tests as acceptance criterion → Task 2 step 5

**Placeholder scan:** No TBDs. All code shown in full.

**Type consistency:**
- `BodyExtras` record defined and used within `CallGraphBuilder.java` ✅
- `collapseBridgeMethods` and `collapseCallsiteBridges` signatures unchanged from existing tests ✅
- `CallGraphResult(graph, callsites, methodLines)` component order unchanged ✅
