# Reaching Conditions Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract per-path branch conditions and implicit null conditions required to reach a sink line in a method, delivered via a new `reaching-conditions` CLI command.

**Architecture:** Fix `IntraproceduralSlicer` to enumerate parallel paths via DFS (instead of merging into one flat list). Implement `ReachingConditionsExtractor` in `bytecode-analysis` that does forward DFS from method entry to sink, collecting explicit `JIfStmt` conditions with polarity and implicit null conditions from field dereferences. Wire through a new `ReachingConditionsCommand` in `bytecode-cli`.

**Tech Stack:** SootUp 2.0.0 (`StmtGraph`, `JIfStmt`, `JAssignStmt`, `JInstanceFieldRef`), picocli, JUnit 5, Jackson.

---

## File Map

| File | Action | Purpose |
|------|--------|---------|
| `test-fixtures/src/com/example/app/ReachingConditionsFixture.java` | Create | Fixture with diamond CFG and field-dereference methods |
| `java/bytecode-analysis/src/main/java/tools/bytecode/IntraproceduralSlicer.java` | Modify | Replace BFS merge with DFS path enumeration |
| `java/bytecode-analysis/src/test/java/tools/bytecode/IntraproceduralSlicerTest.java` | Modify | Update assertions for new `paths` output structure |
| `java/bytecode-analysis/src/main/java/tools/bytecode/ReachingConditionsExtractor.java` | Create | Forward DFS + condition extraction |
| `java/bytecode-analysis/src/test/java/tools/bytecode/ReachingConditionsExtractorTest.java` | Create | Unit tests for extractor |
| `java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java` | Create | picocli subcommand |
| `java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java` | Modify | Register new subcommand |
| `test-fixtures/tests/test_reaching_conditions.sh` | Create | E2E test |

---

## Task 1: Add `ReachingConditionsFixture` and compile it

**Files:**
- Create: `test-fixtures/src/com/example/app/ReachingConditionsFixture.java`

- [ ] **Step 1: Create the fixture class**

```java
package com.example.app;

/**
 * Fixture for reaching conditions tests.
 * Methods designed with known CFG shapes and field access patterns.
 */
public class ReachingConditionsFixture {

  private OrderRepository repo;

  /**
   * Diamond CFG: two paths converge at println (the sink).
   *
   * <p>Path 1: x > 0 is true → msg = "positive" → println
   *
   * <p>Path 2: x > 0 is false → msg = "non-positive" → println
   */
  public void branchThenSink(int x) {
    String msg;
    if (x > 0) {
      msg = "positive";
    } else {
      msg = "non-positive";
    }
    System.out.println(msg);
  }

  /**
   * Field dereference: accessing this.repo before calling findById means repo must be non-null.
   */
  public String fieldAccess(int id) {
    return repo.findById(id);
  }
}
```

- [ ] **Step 2: Compile the fixture**

Run from repo root:
```bash
javac -g -d test-fixtures/classes \
  test-fixtures/src/com/example/app/*.java
```
Expected: exits 0, no errors.

- [ ] **Step 3: Commit**

```bash
git add test-fixtures/src/com/example/app/ReachingConditionsFixture.java
git commit -m "test: add ReachingConditionsFixture with diamond CFG and field dereference"
```

---

## Task 2: Write failing tests for `IntraproceduralSlicer` parallel paths

**Files:**
- Modify: `java/bytecode-analysis/src/test/java/tools/bytecode/IntraproceduralSlicerTest.java`

The slicer currently returns one merged `List<Stmt>` per method trace. After the fix, each method trace will have a `"paths"` list where each path has its own `stmtCount`, `stmtDetails`, and `sourceTrace`. These tests must be written first and must fail against the current code.

- [ ] **Step 1: Add a `PathEnumeration` nested class with failing tests**

Add the following nested class inside `IntraproceduralSlicerTest`, after the existing `BacktrackBehavior` class:

```java
@Nested
class PathEnumeration {

  private static final String FIXTURE = "com.example.app.ReachingConditionsFixture";

  @Test
  void diamondMethod_producesTwoPaths() {
    Map<String, Object> result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
    @SuppressWarnings("unchecked")
    List<?> paths = (List<?>) traces.get(0).get("paths");
    assertEquals(2, paths.size());
  }

  @Test
  void linearMethod_producesOnePath() {
    Map<String, Object> result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "fieldAccess"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
    @SuppressWarnings("unchecked")
    List<?> paths = (List<?>) traces.get(0).get("paths");
    assertEquals(1, paths.size());
  }

  @Test
  void methodTrace_hasPathsKey_notFlatStmtCount() {
    Map<String, Object> result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
    Map<String, Object> trace = traces.get(0);
    assertTrue(trace.containsKey("paths"), "trace should have 'paths' key");
    assertFalse(trace.containsKey("stmtCount"), "stmtCount should be inside paths, not on trace");
  }

  @Test
  void eachPath_hasStmtCountAndSourceTrace() {
    Map<String, Object> result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> paths = (List<Map<String, Object>>) traces.get(0).get("paths");
    for (Map<String, Object> path : paths) {
      assertTrue(path.containsKey("stmtCount"), "each path must have stmtCount");
      assertTrue(path.containsKey("sourceTrace"), "each path must have sourceTrace");
      assertTrue(path.containsKey("stmtDetails"), "each path must have stmtDetails");
    }
  }
}
```

Also update the existing `maxLineIn` helper — it already exists, no change needed. But update `totalStmtCount` and `sourceLinesIn` in the existing test class to navigate through `paths`:

Replace:
```java
@SuppressWarnings("unchecked")
private static int totalStmtCount(Map<String, Object> result) {
  return ((List<Map<String, Object>>) result.get("traces"))
      .stream().mapToInt(t -> (int) t.get("stmtCount")).sum();
}

@SuppressWarnings("unchecked")
private static List<Integer> sourceLinesIn(Map<String, Object> result) {
  return ((List<Map<String, Object>>) result.get("traces"))
      .stream()
          .flatMap(t -> ((List<Map<String, Object>>) t.get("sourceTrace")).stream())
          .map(entry -> (int) entry.get(StmtAnalyzer.KEY_LINE))
          .collect(java.util.stream.Collectors.toList());
}
```

With:
```java
@SuppressWarnings("unchecked")
private static int totalStmtCount(Map<String, Object> result) {
  return ((List<Map<String, Object>>) result.get("traces"))
      .stream()
      .flatMap(t -> ((List<Map<String, Object>>) t.get("paths")).stream())
      .mapToInt(p -> (int) p.get("stmtCount"))
      .sum();
}

@SuppressWarnings("unchecked")
private static List<Integer> sourceLinesIn(Map<String, Object> result) {
  return ((List<Map<String, Object>>) result.get("traces"))
      .stream()
      .flatMap(t -> ((List<Map<String, Object>>) t.get("paths")).stream())
      .flatMap(p -> ((List<Map<String, Object>>) p.get("sourceTrace")).stream())
      .map(entry -> (int) entry.get(StmtAnalyzer.KEY_LINE))
      .collect(java.util.stream.Collectors.toList());
}
```

Also update the existing test `tracesContainMethodAndSourceTraceFields`:

Replace:
```java
@Test
void tracesContainMethodAndSourceTraceFields() {
  int toLine = anyLineIn(ORDER_SERVICE, "processOrder");
  Map<String, Object> result = slicer.trace(ORDER_SERVICE, -1, toLine);
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
  Map<String, Object> first = traces.get(0);
  assertTrue(first.containsKey("method"));
  assertTrue(first.containsKey("sourceTrace"));
  assertTrue(first.containsKey("stmtDetails"));
}
```

With:
```java
@Test
void tracesContainMethodAndSourceTraceFields() {
  int toLine = anyLineIn(ORDER_SERVICE, "processOrder");
  Map<String, Object> result = slicer.trace(ORDER_SERVICE, -1, toLine);
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
  Map<String, Object> first = traces.get(0);
  assertTrue(first.containsKey("method"));
  assertTrue(first.containsKey("paths"));
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> paths = (List<Map<String, Object>>) first.get("paths");
  assertFalse(paths.isEmpty());
  assertTrue(paths.get(0).containsKey("sourceTrace"));
  assertTrue(paths.get(0).containsKey("stmtDetails"));
}
```

Also update `trace_sameFromAndToLine_sourceTraceHasExactlyOneLine`:

Replace:
```java
@Test
void trace_sameFromAndToLine_sourceTraceHasExactlyOneLine() {
  int line = anyLineIn(ORDER_SERVICE, "processOrder");
  Map<String, Object> result = slicer.trace(ORDER_SERVICE, line, line);
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
  assertFalse(traces.isEmpty());
  List<?> sourceTrace = (List<?>) traces.get(0).get("sourceTrace");
  assertEquals(1, sourceTrace.size());
}
```

With:
```java
@Test
void trace_sameFromAndToLine_sourceTraceHasExactlyOneLine() {
  int line = anyLineIn(ORDER_SERVICE, "processOrder");
  Map<String, Object> result = slicer.trace(ORDER_SERVICE, line, line);
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> traces = (List<Map<String, Object>>) result.get("traces");
  assertFalse(traces.isEmpty());
  @SuppressWarnings("unchecked")
  List<Map<String, Object>> paths = (List<Map<String, Object>>) traces.get(0).get("paths");
  assertFalse(paths.isEmpty());
  List<?> sourceTrace = (List<?>) paths.get(0).get("sourceTrace");
  assertEquals(1, sourceTrace.size());
}
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd java && mvn -pl bytecode-analysis test -Dtest=IntraproceduralSlicerTest -q 2>&1 | tail -20
```
Expected: `PathEnumeration` tests fail (no `paths` key exists yet); existing updated tests may also fail.

- [ ] **Step 3: Commit the failing tests**

```bash
git add java/bytecode-analysis/src/test/java/tools/bytecode/IntraproceduralSlicerTest.java
git commit -m "test(slicer): add failing tests for parallel-path enumeration output"
```

---

## Task 3: Implement `IntraproceduralSlicer` parallel path enumeration

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/IntraproceduralSlicer.java`

- [ ] **Step 1: Replace `backtrack`, `bfsParents`, and `pathFromRoot` with DFS path enumeration**

Remove the following methods entirely (they are replaced):
- `backtrack(StmtGraph<?>, Set<Stmt>, Set<Stmt>)` → replace with new version
- `bfsParents(StmtGraph<?>, Set<Stmt>)` → delete
- `pathFromRoot(Map<Stmt, Stmt>, Stmt)` → delete

Also remove these imports that are no longer needed:
```java
import java.util.ArrayDeque;
import java.util.Objects;
import java.util.Queue;
```

Add the new DFS-based methods:

```java
/**
 * Returns all paths from any fromStmt (or method entry if fromStmts is empty) to any toStmt.
 * Each path is an ordered List<Stmt> in entry→sink direction.
 */
private List<List<Stmt>> backtrack(
    StmtGraph<?> graph, Set<Stmt> fromStmts, Set<Stmt> toStmts) {
  return toStmts.stream()
      .flatMap(sink -> dfsPaths(graph, fromStmts, sink, new ArrayList<>()).stream())
      .collect(Collectors.toList());
}

/**
 * DFS backward from {@code current} toward {@code boundary} (or method entry when boundary is
 * empty). Builds paths in sink→entry order; reverses to entry→sink at terminal nodes.
 *
 * <p>Uses an imperative path accumulator — backward DFS is inherently stateful.
 */
private List<List<Stmt>> dfsPaths(
    StmtGraph<?> graph, Set<Stmt> boundary, Stmt current, List<Stmt> reversePath) {
  if (reversePath.contains(current)) return Collections.emptyList(); // cycle guard
  List<Stmt> newPath = new ArrayList<>(reversePath);
  newPath.add(current);
  if (!boundary.isEmpty() && boundary.contains(current)) {
    Collections.reverse(newPath);
    return List.of(newPath);
  }
  List<Stmt> preds =
      graph.predecessors(current).stream()
          .filter(p -> !newPath.contains(p))
          .collect(Collectors.toList());
  if (preds.isEmpty()) {
    if (boundary.isEmpty()) {
      Collections.reverse(newPath);
      return List.of(newPath);
    }
    return Collections.emptyList(); // did not reach required boundary
  }
  return preds.stream()
      .flatMap(pred -> dfsPaths(graph, boundary, pred, newPath).stream())
      .collect(Collectors.toList());
}
```

- [ ] **Step 2: Update `buildMethodTrace` to use the new return type**

Replace `buildMethodTrace` with:

```java
private Optional<Map<String, Object>> buildMethodTrace(
    SootMethod method, int fromLine, int toLine) {
  Body body = method.getBody();
  StmtGraph<?> graph = body.getStmtGraph();
  Set<Stmt> fromStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, fromLine));
  Set<Stmt> toStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, toLine));
  if (toStmts.isEmpty()) return Optional.empty();

  List<List<Stmt>> paths =
      fromStmts.isEmpty()
          ? backtrack(graph, Collections.emptySet(), toStmts)
          : backtrack(graph, fromStmts, toStmts);
  if (paths.isEmpty() && !fromStmts.isEmpty()) return Optional.empty();

  List<Map<String, Object>> pathOutputs =
      paths.stream()
          .map(
              path -> {
                List<Map<String, Object>> stmtDetails = stmtAnalyzer.buildStmtDetails(path);
                List<Map<String, Object>> sourceTrace =
                    stmtAnalyzer.deduplicateToSourceLines(stmtDetails);
                Map<String, Object> pathMap = new LinkedHashMap<>();
                pathMap.put("stmtCount", path.size());
                pathMap.put("sourceLineCount", sourceTrace.size());
                pathMap.put("sourceTrace", sourceTrace);
                pathMap.put("stmtDetails", stmtDetails);
                return pathMap;
              })
          .collect(Collectors.toList());

  Map<String, Object> methodTrace = new LinkedHashMap<>();
  methodTrace.put("method", method.getName());
  methodTrace.put("methodSignature", method.getSignature().toString());
  methodTrace.put("paths", pathOutputs);
  return Optional.of(methodTrace);
}
```

- [ ] **Step 3: Run all slicer tests to verify they pass**

```bash
cd java && mvn -pl bytecode-analysis test -Dtest=IntraproceduralSlicerTest -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS`, all tests pass.

- [ ] **Step 4: Run full Java test suite to check no regressions**

```bash
cd java && mvn test -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/IntraproceduralSlicer.java
git commit -m "feat(slicer): enumerate parallel paths via DFS instead of BFS merge"
```

---

## Task 4: Write failing tests for `ReachingConditionsExtractor`

**Files:**
- Create: `java/bytecode-analysis/src/test/java/tools/bytecode/ReachingConditionsExtractorTest.java`

- [ ] **Step 1: Create the test file**

```java
package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class ReachingConditionsExtractorTest {

  private static ReachingConditionsExtractor extractor;
  private static MethodResolver resolver;
  private static StmtAnalyzer stmtAnalyzer;
  private static final String FIXTURE = "com.example.app.ReachingConditionsFixture";

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    JavaView view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    stmtAnalyzer = new StmtAnalyzer();
    resolver = new MethodResolver(view, stmtAnalyzer);
    extractor = new ReachingConditionsExtractor(stmtAnalyzer);
  }

  @Nested
  class SinkValidation {

    @Test
    void throws_whenSinkLineNotInMethod() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      assertThrows(RuntimeException.class, () -> extractor.extract(method, 99999));
    }
  }

  @Nested
  class PathCount {

    @Test
    void linearMethod_producesOnePath() {
      SootMethod method = resolver.resolveByName(FIXTURE, "fieldAccess");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      assertEquals(1, result.size());
    }

    @Test
    void diamondCfg_producesTwoPaths() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      assertEquals(2, result.size());
    }
  }

  @Nested
  class PathIndex {

    @Test
    void pathIndicesAreZeroBasedSequential() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      List<Integer> indices =
          result.stream().map(p -> (Integer) p.get("path_index")).collect(Collectors.toList());
      assertEquals(List.of(0, 1), indices);
    }
  }

  @Nested
  class ExplicitConditions {

    @Test
    void linearMethod_hasNoExplicitConditions() {
      SootMethod method = resolver.resolveByName(FIXTURE, "fieldAccess");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      long explicitCount = conditionsOfType(result.get(0), "explicit");
      assertEquals(0, explicitCount);
    }

    @Test
    void diamondCfg_eachPathHasOneExplicitCondition() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      for (Map<String, Object> path : result) {
        long explicitCount = conditionsOfType(path, "explicit");
        assertEquals(1, explicitCount, "each path should have exactly one explicit condition");
      }
    }

    @Test
    void diamondCfg_pathsHaveOppositePolarity() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      Set<String> polarities =
          result.stream()
              .flatMap(p -> conditionsStream(p, "explicit"))
              .map(c -> (String) c.get("polarity"))
              .collect(Collectors.toSet());
      assertEquals(Set.of("true", "false"), polarities);
    }

    @Test
    void explicitCondition_hasJimpleAndSourceFields() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      Map<String, Object> condition =
          conditionsStream(result.get(0), "explicit").findFirst().orElseThrow();
      assertTrue(condition.containsKey("jimple"), "explicit condition must have 'jimple' field");
      assertTrue(condition.containsKey("source"), "explicit condition must have 'source' field");
      assertFalse(((String) condition.get("jimple")).isBlank());
      assertFalse(((String) condition.get("source")).isBlank());
    }
  }

  @Nested
  class ImplicitNullConditions {

    @Test
    void fieldAccess_producesImplicitNullCondition() {
      SootMethod method = resolver.resolveByName(FIXTURE, "fieldAccess");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      long implicitCount = conditionsOfType(result.get(0), "implicit_null");
      assertTrue(implicitCount > 0, "field dereference should produce at least one implicit_null");
    }

    @Test
    void implicitNullCondition_hasNotNullPolarity() {
      SootMethod method = resolver.resolveByName(FIXTURE, "fieldAccess");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      conditionsStream(result.get(0), "implicit_null")
          .forEach(c -> assertEquals("not_null", c.get("polarity")));
    }

    @Test
    void implicitNullCondition_hasJimpleAndSourceFields() {
      SootMethod method = resolver.resolveByName(FIXTURE, "fieldAccess");
      int sinkLine = maxLine(method);
      List<Map<String, Object>> result = extractor.extract(method, sinkLine);
      Map<String, Object> condition =
          conditionsStream(result.get(0), "implicit_null").findFirst().orElseThrow();
      assertTrue(condition.containsKey("jimple"));
      assertTrue(condition.containsKey("source"));
    }
  }

  @Nested
  class Immutability {

    @Test
    void doesNotMutateMethod() {
      SootMethod method = resolver.resolveByName(FIXTURE, "branchThenSink");
      int sinkLine = maxLine(method);
      String signatureBefore = method.getSignature().toString();
      extractor.extract(method, sinkLine);
      assertEquals(signatureBefore, method.getSignature().toString());
    }
  }

  // ── Helpers ─────────────────────────────────────────────────────────────────

  private static int maxLine(SootMethod method) {
    return method.getBody().getStmtGraph().getNodes().stream()
        .mapToInt(stmtAnalyzer::stmtLine)
        .filter(l -> l > 0)
        .max()
        .orElseThrow();
  }

  @SuppressWarnings("unchecked")
  private static long conditionsOfType(Map<String, Object> path, String type) {
    return ((List<Map<String, Object>>) path.get("conditions"))
        .stream().filter(c -> type.equals(c.get("type"))).count();
  }

  @SuppressWarnings("unchecked")
  private static java.util.stream.Stream<Map<String, Object>> conditionsStream(
      Map<String, Object> path, String type) {
    return ((List<Map<String, Object>>) path.get("conditions"))
        .stream().filter(c -> type.equals(c.get("type")));
  }
}
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd java && mvn -pl bytecode-analysis test -Dtest=ReachingConditionsExtractorTest -q 2>&1 | tail -20
```
Expected: compilation failure — `ReachingConditionsExtractor` does not exist yet.

- [ ] **Step 3: Commit the failing tests**

```bash
git add java/bytecode-analysis/src/test/java/tools/bytecode/ReachingConditionsExtractorTest.java
git commit -m "test(reaching-conditions): add failing tests for ReachingConditionsExtractor"
```

---

## Task 5: Implement `ReachingConditionsExtractor`

**Files:**
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/ReachingConditionsExtractor.java`

- [ ] **Step 1: Create the extractor**

```java
package tools.bytecode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.JInstanceFieldRef;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.jimple.common.stmt.JIfStmt;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.jimple.javabytecode.stmt.BranchingStmt;
import sootup.core.model.SootMethod;

class ReachingConditionsExtractor {

  private static final String KEY_PATH_INDEX = "path_index";
  private static final String KEY_CONDITIONS = "conditions";
  private static final String KEY_TYPE = "type";
  private static final String KEY_JIMPLE = "jimple";
  private static final String KEY_SOURCE = "source";
  private static final String KEY_POLARITY = "polarity";
  private static final String TYPE_EXPLICIT = "explicit";
  private static final String TYPE_IMPLICIT_NULL = "implicit_null";

  private final StmtAnalyzer stmtAnalyzer;

  ReachingConditionsExtractor(StmtAnalyzer stmtAnalyzer) {
    this.stmtAnalyzer = stmtAnalyzer;
  }

  /**
   * Extracts reaching conditions for every path from the method entry to {@code sinkLine}.
   *
   * @throws RuntimeException if {@code sinkLine} does not exist in the method's CFG
   */
  List<Map<String, Object>> extract(SootMethod method, int sinkLine) {
    StmtGraph<?> graph = method.getBody().getStmtGraph();
    Set<Stmt> sinkStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, sinkLine));
    if (sinkStmts.isEmpty()) {
      throw new RuntimeException(
          "No statement at line " + sinkLine + " in method " + method.getName());
    }
    Stmt entry = graph.getStartingStmt();
    List<List<Stmt>> paths = enumeratePaths(graph, entry, sinkStmts);
    List<Map<String, Object>> result = new ArrayList<>();
    for (int i = 0; i < paths.size(); i++) {
      Map<String, Object> pathResult = new LinkedHashMap<>();
      pathResult.put(KEY_PATH_INDEX, i);
      pathResult.put(KEY_CONDITIONS, extractConditions(graph, paths.get(i)));
      result.add(pathResult);
    }
    return result;
  }

  /** Forward DFS from {@code entry} to any statement in {@code sinks}. */
  private List<List<Stmt>> enumeratePaths(
      StmtGraph<?> graph, Stmt entry, Set<Stmt> sinks) {
    return dfsPaths(graph, entry, sinks, new LinkedHashSet<>(), new ArrayList<>());
  }

  /**
   * DFS forward; appends {@code current} to {@code pathSoFar} at each step. Uses an imperative
   * accumulator — forward DFS is inherently stateful.
   */
  private List<List<Stmt>> dfsPaths(
      StmtGraph<?> graph,
      Stmt current,
      Set<Stmt> sinks,
      Set<Stmt> visited,
      List<Stmt> pathSoFar) {
    if (visited.contains(current)) return Collections.emptyList(); // cycle guard
    List<Stmt> newPath = new ArrayList<>(pathSoFar);
    newPath.add(current);
    if (sinks.contains(current)) {
      return List.of(newPath);
    }
    Set<Stmt> newVisited = new LinkedHashSet<>(visited);
    newVisited.add(current);
    return graph.successors(current).stream()
        .flatMap(succ -> dfsPaths(graph, succ, sinks, newVisited, newPath).stream())
        .collect(Collectors.toList());
  }

  /**
   * Extracts conditions from a path. Iterates consecutive pairs (stmt, nextStmt) to determine
   * branch polarity; also checks each stmt for field dereferences.
   */
  private List<Map<String, Object>> extractConditions(StmtGraph<?> graph, List<Stmt> path) {
    List<Map<String, Object>> conditions = new ArrayList<>();
    for (int i = 0; i < path.size() - 1; i++) {
      Stmt stmt = path.get(i);
      Stmt nextStmt = path.get(i + 1);
      if (stmt instanceof JIfStmt jIfStmt) {
        conditions.add(explicitCondition(graph, jIfStmt, nextStmt));
      }
      conditions.addAll(implicitNullConditions(stmt));
    }
    // Check the sink statement itself for field dereferences
    if (!path.isEmpty()) {
      conditions.addAll(implicitNullConditions(path.get(path.size() - 1)));
    }
    return conditions;
  }

  private Map<String, Object> explicitCondition(
      StmtGraph<?> graph, JIfStmt jIfStmt, Stmt nextStmt) {
    boolean isTrueBranch = graph.getBranchTargetsOf((BranchingStmt) jIfStmt).contains(nextStmt);
    String conditionStr = jIfStmt.getCondition().toString();
    Map<String, Object> condition = new LinkedHashMap<>();
    condition.put(KEY_TYPE, TYPE_EXPLICIT);
    condition.put(KEY_JIMPLE, conditionStr);
    condition.put(KEY_SOURCE, conditionStr); // best-effort: Jimple local names often match source
    condition.put(KEY_POLARITY, isTrueBranch ? "true" : "false");
    return condition;
  }

  /**
   * Finds field dereferences in {@code stmt}. In Jimple 3-address form, field reads always appear
   * as {@code JAssignStmt} where the rhs is a {@code JInstanceFieldRef}. Each such dereference
   * implies the base object must be non-null.
   */
  private List<Map<String, Object>> implicitNullConditions(Stmt stmt) {
    if (!(stmt instanceof JAssignStmt<?, ?> assignStmt)) return Collections.emptyList();
    Value rhs = assignStmt.getRightOp();
    if (!(rhs instanceof JInstanceFieldRef fieldRef)) return Collections.emptyList();
    String jimpleStr = fieldRef.toString();
    String baseStr = fieldRef.getBase().toString();
    Map<String, Object> condition = new LinkedHashMap<>();
    condition.put(KEY_TYPE, TYPE_IMPLICIT_NULL);
    condition.put(KEY_JIMPLE, jimpleStr);
    condition.put(KEY_SOURCE, baseStr.equals("r0") ? "this." + fieldRef.getFieldSignature().getName() : jimpleStr);
    condition.put(KEY_POLARITY, "not_null");
    return List.of(condition);
  }
}
```

- [ ] **Step 2: Run the tests**

```bash
cd java && mvn -pl bytecode-analysis test -Dtest=ReachingConditionsExtractorTest -q 2>&1 | tail -30
```
Expected: `BUILD SUCCESS`, all tests pass.

- [ ] **Step 3: Run full test suite**

```bash
cd java && mvn test -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS`.

- [ ] **Step 4: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/ReachingConditionsExtractor.java
git commit -m "feat(reaching-conditions): implement ReachingConditionsExtractor"
```

---

## Task 6: Implement `ReachingConditionsCommand` and register in CLI

**Files:**
- Create: `java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java`

- [ ] **Step 1: Write a failing parse test for the new command**

Create `java/bytecode-cli/src/test/java/tools/bytecode/cli/ReachingConditionsCommandParseTest.java`:

```java
package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;
import picocli.CommandLine;

class ReachingConditionsCommandParseTest {

  @Test
  void parsesRequiredOptions() {
    CLI cli = new CLI();
    CommandLine cmd = new CommandLine(cli);
    int exitCode =
        cmd.execute(
            "myclasspath",
            "reaching-conditions",
            "--class",
            "com.example.Foo",
            "--method",
            "bar",
            "--to",
            "42");
    assertNotEquals(2, exitCode, "exit code 2 means parse error");
  }

  @Test
  void missingClassOption_causesParseError() {
    CLI cli = new CLI();
    CommandLine cmd = new CommandLine(cli);
    int exitCode = cmd.execute("myclasspath", "reaching-conditions", "--method", "bar", "--to", "42");
    assertEquals(2, exitCode);
  }

  @Test
  void missingMethodOption_causesParseError() {
    CLI cli = new CLI();
    CommandLine cmd = new CommandLine(cli);
    int exitCode =
        cmd.execute("myclasspath", "reaching-conditions", "--class", "com.example.Foo", "--to", "42");
    assertEquals(2, exitCode);
  }

  @Test
  void missingToOption_causesParseError() {
    CLI cli = new CLI();
    CommandLine cmd = new CommandLine(cli);
    int exitCode =
        cmd.execute(
            "myclasspath", "reaching-conditions", "--class", "com.example.Foo", "--method", "bar");
    assertEquals(2, exitCode);
  }
}
```

Run to verify it fails:
```bash
cd java && mvn -pl bytecode-cli test -Dtest=ReachingConditionsCommandParseTest -q 2>&1 | tail -10
```
Expected: compilation failure — `ReachingConditionsCommand` does not exist yet.

- [ ] **Step 2: Create `ReachingConditionsCommand`**

```java
package tools.bytecode.cli;

import java.util.List;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;
import tools.bytecode.MethodResolver;
import tools.bytecode.ReachingConditionsExtractor;
import tools.bytecode.StmtAnalyzer;

@Command(
    name = "reaching-conditions",
    mixinStandardHelpOptions = true,
    description = {
      "Extract the conditions required to reach a specific sink line in a method.",
      "Outputs a JSON array — one object per path — each with a 'conditions' list.",
      "Each condition has: type (explicit|implicit_null), jimple, source, polarity."
    })
class ReachingConditionsCommand extends BaseCommand {

  @Option(
      names = "--class",
      required = true,
      description = "Fully qualified class name (e.g. com.example.Foo)")
  String className;

  @Option(names = "--method", required = true, description = "Method name")
  String methodName;

  @Option(names = "--to", required = true, description = "Sink line number (1-based source line)")
  int sinkLine;

  @Override
  public void run() {
    try {
      JavaView view =
          new JavaView(List.of(new JavaClassPathAnalysisInputLocation(parent.classpath)));
      StmtAnalyzer stmtAnalyzer = new StmtAnalyzer();
      MethodResolver resolver = new MethodResolver(view, stmtAnalyzer);
      ReachingConditionsExtractor extractor = new ReachingConditionsExtractor(stmtAnalyzer);
      var method = resolver.resolveByName(className, methodName);
      writeOutput(extractor.extract(method, sinkLine));
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }
}
```

- [ ] **Step 3: Register the command in `CLI.java`**

In `CLI.java`, add `ReachingConditionsCommand.class` to the `subcommands` annotation:

Replace:
```java
subcommands = {
  DumpCommand.class,
  BuildCgCommand.class,
  XtraceCommand.class,
  DdgInterCfgCommand.class,
  DdgSliceCommand.class
})
```

With:
```java
subcommands = {
  DumpCommand.class,
  BuildCgCommand.class,
  XtraceCommand.class,
  DdgInterCfgCommand.class,
  DdgSliceCommand.class,
  ReachingConditionsCommand.class
})
```

Also update the description line listing subcommands from:
```java
"Subcommands: buildcg  dump  xtrace  ddg-inter-cfg  ddg-slice",
```
To:
```java
"Subcommands: buildcg  dump  xtrace  ddg-inter-cfg  ddg-slice  reaching-conditions",
```

- [ ] **Step 4: Run the parse tests**

```bash
cd java && mvn -pl bytecode-cli test -Dtest=ReachingConditionsCommandParseTest -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS`, all tests pass.

- [ ] **Step 5: Run full test suite and build fat-jar**

```bash
cd java && mvn package -DskipTests -q 2>&1 | tail -10
```
Expected: `BUILD SUCCESS`.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java \
        java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java \
        java/bytecode-cli/src/test/java/tools/bytecode/cli/ReachingConditionsCommandParseTest.java
git commit -m "feat(cli): add reaching-conditions subcommand"
```

---

## Task 7: Add E2E test

**Files:**
- Modify: `test-fixtures/lib-test.sh` (add fixture dump to `setup`)
- Create: `test-fixtures/tests/test_reaching_conditions.sh`

- [ ] **Step 1: Add fixture dump to `lib-test.sh` `setup` function**

In `test-fixtures/lib-test.sh`, add the following line at the end of the `setup()` function body (before the closing `}`), after the last existing dump line:

```bash
$B dump com.example.app.ReachingConditionsFixture > "$OUT/dump-rc-fixture.json"
```

- [ ] **Step 2: Create the E2E test**

Create `test-fixtures/tests/test_reaching_conditions.sh`:

```bash
#!/usr/bin/env bash
# Test: reaching-conditions outputs per-path condition lists.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "reaching-conditions"

# Extract line numbers from fixture dump
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-rc-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-rc-fixture.json")
FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

# ── branchThenSink: diamond CFG ──────────────────────────────────────────────

$B reaching-conditions \
  --class "$FIXTURE_CLASS" \
  --method branchThenSink \
  --to "$BRANCH_SINK" \
  > "$OUT/rc-branch.json"

assert_json_field "$OUT/rc-branch.json" 'length' '2' \
  "diamond CFG produces two paths"

assert_json_contains "$OUT/rc-branch.json" \
  'any(.[]; .conditions | any(.type == "explicit" and .polarity == "true"))' \
  "one path takes the true branch"

assert_json_contains "$OUT/rc-branch.json" \
  'any(.[]; .conditions | any(.type == "explicit" and .polarity == "false"))' \
  "one path takes the false branch"

assert_json_contains "$OUT/rc-branch.json" \
  'all(.[]; .conditions | any(.type == "explicit"))' \
  "every path has at least one explicit condition"

# ── fieldAccess: implicit null condition ─────────────────────────────────────

$B reaching-conditions \
  --class "$FIXTURE_CLASS" \
  --method fieldAccess \
  --to "$FIELD_SINK" \
  > "$OUT/rc-field.json"

assert_json_field "$OUT/rc-field.json" 'length' '1' \
  "linear method produces one path"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].conditions | any(.type == "implicit_null" and .polarity == "not_null")' \
  "field dereference produces implicit not_null condition"

assert_json_contains "$OUT/rc-field.json" \
  '.[0].path_index == 0' \
  "path_index is 0 for single path"

report
```

- [ ] **Step 3: Make the test executable**

```bash
chmod +x test-fixtures/tests/test_reaching_conditions.sh
```

- [ ] **Step 4: Run the E2E test in isolation**

```bash
bash test-fixtures/tests/test_reaching_conditions.sh
```
Expected: all assertions pass.

- [ ] **Step 5: Run the full E2E suite**

```bash
bash test-fixtures/run-e2e.sh
```
Expected: all test cases pass.

- [ ] **Step 6: Commit**

```bash
git add test-fixtures/lib-test.sh \
        test-fixtures/tests/test_reaching_conditions.sh
git commit -m "test(e2e): add reaching-conditions E2E test"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Covered by |
|---|---|
| Fix `IntraproceduralSlicer` to return `List<List<Stmt>>` | Task 3 |
| `ftrace-intra-slice` output changes from flat to `paths` array | Task 3 (`buildMethodTrace`) |
| Forward DFS from method entry to sink | Task 5 (`enumeratePaths`) |
| Sink not found → error | Task 5 (`extract` throws) |
| Explicit branch conditions with polarity | Task 5 (`explicitCondition`) |
| Implicit null conditions from field dereferences | Task 5 (`implicitNullConditions`) |
| Both `jimple` and `source` fields per condition | Task 5 (both methods) |
| `reaching-conditions --class --method --to` CLI | Task 6 |
| `path_index` in output | Task 5 (`extract`) |
| E2E test with fixture | Task 7 |
| Cycle guard in DFS | Task 3 (`dfsPaths`), Task 5 (`dfsPaths`) |

**Note on chained field access:** The spec mentions chaining (`a.b.c → a != null, a.b != null`). This plan covers the single-hop case (Task 5: one `JInstanceFieldRef` → one `not_null` condition). Full chain reconstruction requires tracking definitions across statements (inter-statement data flow), which is a follow-on task beyond this plan's scope.
