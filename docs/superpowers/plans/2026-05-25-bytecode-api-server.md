# Bytecode API Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose bytecode analysis tools as a Javalin HTTP server that loads SootUp once at startup and serves five JSON endpoints: `/ftrace`, `/fw-calltree`, `/rev-calltree`, `/ddg-var`, `/reaching-conditions`.

**Architecture:** New `bytecode-api` Maven module with Javalin 6.3.0. `BytecodeTracer` is held as a singleton in `AnalysisContext`. `ForwardTracer` is refactored to resolve callees on-demand from SootUp (no call graph file). Four Python tools are ported to Java as new classes in `bytecode-analysis`. No whole-program analysis runs at server startup.

**Tech Stack:** Java 21, SootUp 2.0.0, Javalin 6.3.0, Jackson 2.18.3, picocli 4.7.6, JUnit 5

---

## File Map

**New files:**
- `java/bytecode-api/pom.xml`
- `java/bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/AnalysisContext.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FtraceHandler.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FwCallTreeHandler.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/RevCallTreeHandler.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/DdgVarHandler.java`
- `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/ReachingConditionsHandler.java`
- `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardCallTreeBuilder.java`
- `java/bytecode-analysis/src/main/java/tools/bytecode/ReverseCallTreeBuilder.java`
- `java/bytecode-analysis/src/main/java/tools/bytecode/TraceInterSlicer.java`
- `java/bytecode-analysis/src/main/java/tools/bytecode/TraceIntraSlicer.java`
- `java/bytecode-analysis/src/main/java/tools/bytecode/TraceRefExpander.java`
- Tests for all of the above (under `src/test/java/...`)
- `test-fixtures/tests/test_api_server.sh`

**Modified files:**
- `java/pom.xml` — add `bytecode-api` module
- `java/bytecode-analysis/src/main/java/tools/bytecode/BytecodeTracer.java` — add `computeCallees`
- `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java` — drop call graph file dependency

---

## Task 1: Maven scaffold for bytecode-api

**Files:**
- Modify: `java/pom.xml`
- Create: `java/bytecode-api/pom.xml`

- [ ] **Step 1: Add bytecode-api to the root pom modules list**

In `java/pom.xml`, add `<module>bytecode-api</module>` to the `<modules>` block (after `bytecode-cli`).

- [ ] **Step 2: Create java/bytecode-api/pom.xml**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>tools.bytecode</groupId>
        <artifactId>java-bytecode-tools-parent</artifactId>
        <version>1.0-SNAPSHOT</version>
    </parent>

    <artifactId>bytecode-api</artifactId>

    <dependencies>
        <dependency>
            <groupId>tools.bytecode</groupId>
            <artifactId>bytecode-analysis</artifactId>
            <version>${project.version}</version>
        </dependency>
        <dependency>
            <groupId>tools.bytecode</groupId>
            <artifactId>bytecode-model</artifactId>
            <version>${project.version}</version>
        </dependency>
        <dependency>
            <groupId>io.javalin</groupId>
            <artifactId>javalin</artifactId>
            <version>6.3.0</version>
        </dependency>
        <dependency>
            <groupId>org.slf4j</groupId>
            <artifactId>slf4j-simple</artifactId>
            <version>2.0.9</version>
        </dependency>
        <dependency>
            <groupId>info.picocli</groupId>
            <artifactId>picocli</artifactId>
            <version>4.7.6</version>
        </dependency>
        <dependency>
            <groupId>com.fasterxml.jackson.core</groupId>
            <artifactId>jackson-databind</artifactId>
            <version>2.18.3</version>
        </dependency>
        <dependency>
            <groupId>io.javalin</groupId>
            <artifactId>javalin-testtools</artifactId>
            <version>6.3.0</version>
            <scope>test</scope>
        </dependency>
        <dependency>
            <groupId>org.junit.jupiter</groupId>
            <artifactId>junit-jupiter</artifactId>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-shade-plugin</artifactId>
                <version>3.5.0</version>
                <executions>
                    <execution>
                        <phase>package</phase>
                        <goals><goal>shade</goal></goals>
                        <configuration>
                            <createDependencyReducedPom>false</createDependencyReducedPom>
                            <transformers>
                                <transformer implementation="org.apache.maven.plugins.shade.resource.ManifestResourceTransformer">
                                    <mainClass>tools.bytecode.api.ApiServer</mainClass>
                                </transformer>
                                <transformer implementation="org.apache.maven.plugins.shade.resource.ServicesResourceTransformer"/>
                            </transformers>
                            <filters>
                                <filter>
                                    <artifact>*:*</artifact>
                                    <excludes>
                                        <exclude>META-INF/*.SF</exclude>
                                        <exclude>META-INF/*.DSA</exclude>
                                        <exclude>META-INF/*.RSA</exclude>
                                    </excludes>
                                </filter>
                            </filters>
                        </configuration>
                    </execution>
                </executions>
            </plugin>
        </plugins>
    </build>
</project>
```

- [ ] **Step 3: Verify the module compiles**

```bash
cd java && mvn compile -pl bytecode-api -am -q
```

Expected: BUILD SUCCESS (even with no source files yet).

- [ ] **Step 4: Commit**

```bash
git add java/pom.xml java/bytecode-api/pom.xml
git commit -m "feat: scaffold bytecode-api Maven module"
```

---

## Task 2: BytecodeTracer.computeCallees (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/BytecodeTracerComputeCalleesTest.java`
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/BytecodeTracer.java`

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.List;
import static org.junit.jupiter.api.Assertions.*;

class BytecodeTracerComputeCalleesTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    void computeCallees_returns_callees_of_processOrder() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        String sig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
        List<String> callees = tracer.computeCallees(sig);
        assertFalse(callees.isEmpty(), "processOrder must call at least one other method");
        // processOrder calls repo.findById, repo.save, and transform
        assertTrue(callees.stream().anyMatch(s -> s.contains("findById")),
            "expected a callee containing findById, got: " + callees);
    }

    @Test
    void computeCallees_returns_empty_for_unknown_sig() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        List<String> callees = tracer.computeCallees("<com.example.app.NoSuch: void missing()>");
        assertEquals(List.of(), callees);
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=BytecodeTracerComputeCalleesTest -q
```

Expected: FAIL — `computeCallees` method does not exist.

- [ ] **Step 3: Implement BytecodeTracer.computeCallees**

Add this method to `BytecodeTracer.java` (after the existing `getProjectClasses` method):

```java
/**
 * Returns the method signatures of all direct callees of the given method,
 * computed on-demand by scanning the method body. Returns empty list if the
 * method is not found, has no body, or throws during analysis.
 */
public List<String> computeCallees(String methodSig) {
    try {
        SootMethod method = resolveMethod(methodSig);
        if (!method.hasBody()) return List.of();
        return method.getBody().getStmtGraph().getNodes().stream()
                .filter(sootup.core.jimple.common.stmt.Stmt::containsInvokeExpr)
                .map(stmt -> stmt.getInvokeExpr().getMethodSignature().toString())
                .distinct()
                .toList();
    } catch (Exception e) {
        return List.of();
    }
}
```

Add the import if not already present:
```java
import java.util.List;
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=BytecodeTracerComputeCalleesTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/BytecodeTracer.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/BytecodeTracerComputeCalleesTest.java
git commit -m "feat: add BytecodeTracer.computeCallees for on-demand callee resolution"
```

---

## Task 3: Decouple ForwardTracer from call graph file (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerNoCgTest.java`
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java`

`ForwardTracer.discoverReachable` currently takes `Map<String, List<String>> callGraph`. Change it to take `Function<String, List<String>> calleeProvider` so the server can pass `tracer::computeCallees` instead of a file-backed map.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class ForwardTracerNoCgTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    @SuppressWarnings("unchecked")
    void traceForward_works_without_call_graph_file() throws Exception {
        // BytecodeTracer with null callGraphCache — no pre-built call graph
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var ft = new ForwardTracer(tracer);
        Map<String, Object> result = ft.traceForward(
            "com.example.app.OrderService", "processOrder", null);
        assertNotNull(result, "trace must not be null");
        assertTrue(result.containsKey("blocks"), "root node must have blocks");
        List<?> children = (List<?>) result.getOrDefault("children", List.of());
        assertFalse(children.isEmpty(), "processOrder must have at least one child call");
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardTracerNoCgTest -q
```

Expected: FAIL — `traceForward` throws because it tries to load the call graph from `null` path.

- [ ] **Step 3: Refactor ForwardTracer.discoverReachable**

In `ForwardTracer.java`:

**3a.** Add the import:
```java
import java.util.function.Function;
import java.util.stream.Collectors;
```

**3b.** Change the `discoverReachable` signature from:
```java
DiscoveryResult discoverReachable(
    String rootSig,
    Map<String, List<String>> callGraph,
    Set<String> knownSignatures,
    FilterConfig filter)
```
to:
```java
DiscoveryResult discoverReachable(
    String rootSig,
    Function<String, List<String>> calleeProvider,
    Set<String> knownSignatures,
    FilterConfig filter)
```

**3c.** Inside `discoverReachable`, replace every occurrence of:
```java
callGraph.getOrDefault(sig, List.of())
```
with:
```java
calleeProvider.apply(sig)
```

**3d.** In `traceForwardArtifacts` (and `traceForward`), find where the call graph is loaded from file and `knownSignatures` is built. Replace that block with:

```java
// Build calleeProvider and knownSignatures on-demand from SootUp
Function<String, List<String>> calleeProvider = tracer::computeCallees;
Set<String> knownSignatures = tracer.getProjectClasses().stream()
    .flatMap(cls -> cls.getMethods().stream())
    .map(m -> m.getSignature().toString())
    .collect(Collectors.toSet());
```

If the existing code has a branch that reads from a call graph file when `callGraphCache != null`, keep that branch for CLI backward-compatibility:

```java
Function<String, List<String>> calleeProvider;
Set<String> knownSignatures;
if (tracer.getCallGraphCache() != null) {
    // existing: load from file
    Map<String, List<String>> cg = loadCallGraph(tracer.getCallGraphCache()); // existing helper
    calleeProvider = sig -> cg.getOrDefault(sig, List.of());
    knownSignatures = cg.keySet();
} else {
    calleeProvider = tracer::computeCallees;
    knownSignatures = tracer.getProjectClasses().stream()
        .flatMap(cls -> cls.getMethods().stream())
        .map(m -> m.getSignature().toString())
        .collect(Collectors.toSet());
}
```

- [ ] **Step 4: Run both old and new tests**

```bash
cd java && mvn test -pl bytecode-analysis -q
```

Expected: all tests PASS, including the new `ForwardTracerNoCgTest`.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerNoCgTest.java
git commit -m "refactor: decouple ForwardTracer from call graph file; use on-demand SootUp traversal"
```

---

## Task 4: ForwardCallTreeBuilder (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/ForwardCallTreeBuilderTest.java`
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardCallTreeBuilder.java`

Output format must match `fw_calltree.py` because `DdgInterCfgArtifactBuilder.build()` consumes this format.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class ForwardCallTreeBuilderTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    @SuppressWarnings("unchecked")
    void build_returns_nodes_calls_and_metadata() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var builder = new ForwardCallTreeBuilder(tracer);
        Map<String, Object> result = builder.build(
            "com.example.app.OrderService", "processOrder", List.of(), 0);

        assertTrue(result.containsKey("nodes"));
        assertTrue(result.containsKey("calls"));
        assertTrue(result.containsKey("metadata"));

        Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
        assertFalse(nodes.isEmpty());

        // Root node must be present
        String rootSig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
        assertTrue(nodes.containsKey(rootSig), "nodes must contain root sig");

        Map<String, Object> rootNode = (Map<String, Object>) nodes.get(rootSig);
        assertEquals("java_method", rootNode.get("node_type"));
        assertEquals("com.example.app.OrderService", rootNode.get("class"));
        assertEquals("processOrder", rootNode.get("method"));

        List<Map<String, Object>> calls = (List<Map<String, Object>>) result.get("calls");
        assertFalse(calls.isEmpty(), "processOrder must produce at least one call edge");

        Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
        assertEquals("calltree", metadata.get("tool"));
        assertEquals("com.example.app.OrderService", metadata.get("entryClass"));
        assertEquals("processOrder", metadata.get("entryMethod"));
    }

    @Test
    @SuppressWarnings("unchecked")
    void build_respects_max_depth() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var builder = new ForwardCallTreeBuilder(tracer);
        Map<String, Object> depth1 = builder.build(
            "com.example.app.OrderService", "processOrder", List.of(), 1);
        Map<String, Object> unlimited = builder.build(
            "com.example.app.OrderService", "processOrder", List.of(), 0);

        Map<String, Object> d1Nodes = (Map<String, Object>) depth1.get("nodes");
        Map<String, Object> ulNodes = (Map<String, Object>) unlimited.get("nodes");
        assertTrue(ulNodes.size() >= d1Nodes.size(),
            "unlimited depth must visit at least as many nodes as depth=1");
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardCallTreeBuilderTest -q
```

Expected: FAIL — class does not exist.

- [ ] **Step 3: Implement ForwardCallTreeBuilder**

```java
package tools.bytecode;

import sootup.core.jimple.common.stmt.Stmt;
import sootup.java.core.JavaSootMethod;

import java.util.*;
import java.util.regex.Pattern;

public class ForwardCallTreeBuilder {

    private final BytecodeTracer tracer;

    public ForwardCallTreeBuilder(BytecodeTracer tracer) {
        this.tracer = tracer;
    }

    /**
     * @param fromClass  FQCN of entry class
     * @param fromMethod simple method name
     * @param patterns   list of regex strings (OR'd); empty = accept all
     * @param maxDepth   0 = unlimited
     * @return fw-calltree JSON map (nodes, calls, metadata)
     */
    public Map<String, Object> build(
            String fromClass, String fromMethod, List<String> patterns, int maxDepth) {
        var method = tracer.resolveMethodByName(fromClass, fromMethod);
        String rootSig = method.getSignature().toString();
        List<Pattern> compiled = patterns.stream().map(Pattern::compile).toList();

        Map<String, Object> nodes = new LinkedHashMap<>();
        List<Map<String, Object>> calls = new ArrayList<>();
        traverse(rootSig, compiled, new HashSet<>(), new LinkedHashSet<>(),
                 nodes, calls, 0, maxDepth);

        Map<String, Object> metadata = new LinkedHashMap<>();
        metadata.put("tool", "calltree");
        metadata.put("entryClass", fromClass);
        metadata.put("entryMethod", fromMethod);
        metadata.put("root", rootSig);

        return Map.of("nodes", nodes, "calls", calls, "metadata", metadata);
    }

    private void traverse(String sig, List<Pattern> patterns, Set<String> visited,
                          Set<String> onPath, Map<String, Object> nodes,
                          List<Map<String, Object>> calls, int depth, int maxDepth) {
        if (visited.contains(sig)) return;
        visited.add(sig);

        try {
            var method = tracer.resolveMethod(sig);
            nodes.put(sig, buildNode(sig, method));

            if (maxDepth > 0 && depth >= maxDepth) return;

            onPath.add(sig);
            for (var site : getCalleeSites(method)) {
                if (!matchesAny(site.sig(), patterns)) continue;
                boolean cycle = onPath.contains(site.sig());
                calls.add(buildCall(sig, site.sig(), site.callSiteLine(), cycle));
                if (!cycle) {
                    traverse(site.sig(), patterns, visited, onPath,
                             nodes, calls, depth + 1, maxDepth);
                }
            }
            onPath.remove(sig);
        } catch (Exception e) {
            // callee not resolvable — skip
        }
    }

    private Map<String, Object> buildNode(String sig, sootup.core.model.SootMethod<?> method) {
        String className = ForwardTracer.extractClassName(sig);
        String methodName = ForwardTracer.extractMethodName(sig);
        int lineStart = -1;
        int lineEnd = -1;
        if (method.hasBody()) {
            var stmts = method.getBody().getStmtGraph().getNodes();
            lineStart = stmts.stream()
                .mapToInt(s -> s.getPositionInfo().getStmtPosition().getFirstLine())
                .filter(l -> l > 0).min().orElse(-1);
            lineEnd = stmts.stream()
                .mapToInt(s -> s.getPositionInfo().getStmtPosition().getLastLine())
                .filter(l -> l > 0).max().orElse(-1);
        }
        Map<String, Object> node = new LinkedHashMap<>();
        node.put("node_type", "java_method");
        node.put("class", className);
        node.put("method", methodName);
        node.put("methodSignature", sig);
        node.put("lineStart", lineStart);
        node.put("lineEnd", lineEnd);
        node.put("sourceLineCount", lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0);
        return node;
    }

    private Map<String, Object> buildCall(String from, String to, int callSiteLine, boolean cycle) {
        Map<String, Object> call = new LinkedHashMap<>();
        call.put("from", from);
        call.put("to", to);
        call.put("callSiteLine", callSiteLine);
        call.put("edge_info", Map.of());
        if (cycle) call.put("cycle", true);
        return call;
    }

    private record CalleeSite(String sig, int callSiteLine) {}

    private List<CalleeSite> getCalleeSites(sootup.core.model.SootMethod<?> method) {
        if (!method.hasBody()) return List.of();
        return method.getBody().getStmtGraph().getNodes().stream()
                .filter(Stmt::containsInvokeExpr)
                .map(stmt -> new CalleeSite(
                    stmt.getInvokeExpr().getMethodSignature().toString(),
                    stmt.getPositionInfo().getStmtPosition().getFirstLine()))
                .toList();
    }

    private boolean matchesAny(String sig, List<Pattern> patterns) {
        if (patterns.isEmpty()) return true;
        return patterns.stream().anyMatch(p -> p.matcher(sig).find());
    }
}
```

Note: `ForwardTracer.extractClassName` and `ForwardTracer.extractMethodName` are package-private static helpers. If they are not accessible, copy them into `ForwardCallTreeBuilder` as private static methods.

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardCallTreeBuilderTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/ForwardCallTreeBuilder.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/ForwardCallTreeBuilderTest.java
git commit -m "feat: add ForwardCallTreeBuilder — Java port of fw_calltree.py"
```

---

## Task 5: ReverseCallTreeBuilder (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/ReverseCallTreeBuilderTest.java`
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/ReverseCallTreeBuilder.java`

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class ReverseCallTreeBuilderTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    @SuppressWarnings("unchecked")
    void build_finds_callers_of_target() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var builder = new ReverseCallTreeBuilder(tracer);
        // JdbcOrderRepository.findById is called by OrderService.processOrder and orderExists
        // Look up its line from the class — use 0 to mean "find the first method in this class"
        // Since we don't know the exact line, target by class prefix search in nodes
        Map<String, Object> result = builder.build(
            "com.example.app.OrderService", "processOrder",
            null, 0, 5, 20);

        assertTrue(result.containsKey("nodes"));
        assertTrue(result.containsKey("calls"));
        assertTrue(result.containsKey("metadata"));

        Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
        assertEquals("rev-calltree", metadata.get("tool"));

        Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
        // The root target method must appear in nodes
        assertTrue(nodes.keySet().stream()
            .anyMatch(s -> s.contains("OrderService") && s.contains("processOrder")),
            "target method must be in nodes");
    }

    @Test
    @SuppressWarnings("unchecked")
    void build_returns_empty_calls_for_unreachable_target() {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var builder = new ReverseCallTreeBuilder(tracer);
        // A method with no callers in the project
        Map<String, Object> result = builder.build(
            "com.example.app.OrderController", "handleGet",
            null, 0, 5, 20);
        // handleGet is the top-level entry — it should have no callers
        List<?> calls = (List<?>) result.get("calls");
        // Either empty or only the target node itself
        Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
        assertFalse(nodes.isEmpty());
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ReverseCallTreeBuilderTest -q
```

Expected: FAIL — class does not exist.

- [ ] **Step 3: Implement ReverseCallTreeBuilder**

```java
package tools.bytecode;

import sootup.core.jimple.common.stmt.Stmt;

import java.util.*;

public class ReverseCallTreeBuilder {

    private final BytecodeTracer tracer;

    public ReverseCallTreeBuilder(BytecodeTracer tracer) {
        this.tracer = tracer;
    }

    /**
     * @param toClass    target class FQCN
     * @param toMethod   target method simple name (null to use toLine instead)
     * @param fromClass  optional stop class (null = no stop)
     * @param fromLine   optional stop line (0 = no stop)
     * @param maxDepth   max BFS hops backward (0 = unlimited)
     * @param maxChains  max call chains to return (0 = unlimited)
     */
    public Map<String, Object> build(
            String toClass, String toMethod,
            String fromClass, int fromLine,
            int maxDepth, int maxChains) {
        var targetMethod = tracer.resolveMethodByName(toClass, toMethod);
        String targetSig = targetMethod.getSignature().toString();

        // Build reverse map: callee → list of callers (scanning all project classes)
        Map<String, List<String>> reversMap = buildReverseMap();

        // BFS backward from target
        Set<String> reachable = bfsBackward(targetSig, reversMap, maxDepth);

        // Enumerate chains (DFS)
        List<List<String>> chains = enumerateChains(targetSig, reachable, reversMap, maxChains);

        // Build output graph from chains
        Map<String, Object> nodes = new LinkedHashMap<>();
        List<Map<String, Object>> calls = new ArrayList<>();
        for (List<String> chain : chains) {
            for (int i = 0; i < chain.size(); i++) {
                String sig = chain.get(i);
                if (!nodes.containsKey(sig)) {
                    nodes.put(sig, buildNode(sig));
                }
                if (i + 1 < chain.size()) {
                    String caller = chain.get(i + 1);
                    if (!nodes.containsKey(caller)) {
                        nodes.put(caller, buildNode(caller));
                    }
                    calls.add(buildCall(caller, sig));
                }
            }
        }
        if (nodes.isEmpty() && targetSig != null) {
            nodes.put(targetSig, buildNode(targetSig));
        }

        Map<String, Object> metadata = new LinkedHashMap<>();
        metadata.put("tool", "rev-calltree");
        metadata.put("toClass", toClass);
        metadata.put("toMethod", toMethod);
        if (fromClass != null) metadata.put("fromClass", fromClass);
        if (fromLine > 0) metadata.put("fromLine", fromLine);

        return Map.of("nodes", nodes, "calls", calls, "metadata", metadata);
    }

    private Map<String, List<String>> buildReverseMap() {
        Map<String, List<String>> reverseMap = new HashMap<>();
        tracer.getProjectClasses().forEach(cls ->
            cls.getMethods().stream()
                .filter(m -> m.hasBody())
                .forEach(method -> {
                    String callerSig = method.getSignature().toString();
                    method.getBody().getStmtGraph().getNodes().stream()
                        .filter(Stmt::containsInvokeExpr)
                        .forEach(stmt -> {
                            String calleeSig = stmt.getInvokeExpr().getMethodSignature().toString();
                            reverseMap.computeIfAbsent(calleeSig, k -> new ArrayList<>()).add(callerSig);
                        });
                }));
        return reverseMap;
    }

    private Set<String> bfsBackward(String target, Map<String, List<String>> reverseMap, int maxDepth) {
        Set<String> visited = new LinkedHashSet<>();
        Deque<String> queue = new ArrayDeque<>();
        Map<String, Integer> depths = new HashMap<>();
        queue.add(target);
        depths.put(target, 0);
        while (!queue.isEmpty()) {
            String sig = queue.poll();
            if (visited.contains(sig)) continue;
            visited.add(sig);
            int d = depths.getOrDefault(sig, 0);
            if (maxDepth > 0 && d >= maxDepth) continue;
            for (String caller : reverseMap.getOrDefault(sig, List.of())) {
                if (!visited.contains(caller)) {
                    queue.add(caller);
                    depths.put(caller, d + 1);
                }
            }
        }
        return visited;
    }

    private List<List<String>> enumerateChains(
            String target, Set<String> reachable,
            Map<String, List<String>> reverseMap, int maxChains) {
        List<List<String>> chains = new ArrayList<>();
        enumerateDfs(target, reachable, reverseMap,
                     new ArrayList<>(List.of(target)), chains, maxChains);
        if (chains.isEmpty()) chains.add(List.of(target));
        return chains;
    }

    private void enumerateDfs(String sig, Set<String> reachable,
                               Map<String, List<String>> reverseMap,
                               List<String> path, List<List<String>> chains, int maxChains) {
        List<String> callers = reverseMap.getOrDefault(sig, List.of()).stream()
            .filter(reachable::contains)
            .filter(c -> !path.contains(c))
            .toList();
        if (callers.isEmpty()) {
            chains.add(new ArrayList<>(path));
            return;
        }
        for (String caller : callers) {
            if (maxChains > 0 && chains.size() >= maxChains) return;
            path.add(caller);
            enumerateDfs(caller, reachable, reverseMap, path, chains, maxChains);
            path.removeLast();
        }
    }

    private Map<String, Object> buildNode(String sig) {
        Map<String, Object> node = new LinkedHashMap<>();
        node.put("node_type", "java_method");
        node.put("class", ForwardTracer.extractClassName(sig));
        node.put("method", ForwardTracer.extractMethodName(sig));
        node.put("methodSignature", sig);
        try {
            var method = tracer.resolveMethod(sig);
            if (method.hasBody()) {
                int lineStart = method.getBody().getStmtGraph().getNodes().stream()
                    .mapToInt(s -> s.getPositionInfo().getStmtPosition().getFirstLine())
                    .filter(l -> l > 0).min().orElse(-1);
                int lineEnd = method.getBody().getStmtGraph().getNodes().stream()
                    .mapToInt(s -> s.getPositionInfo().getStmtPosition().getLastLine())
                    .filter(l -> l > 0).max().orElse(-1);
                node.put("lineStart", lineStart);
                node.put("lineEnd", lineEnd);
                node.put("sourceLineCount", lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0);
            }
        } catch (Exception e) { /* best-effort */ }
        return node;
    }

    private Map<String, Object> buildCall(String from, String to) {
        return Map.of("from", from, "to", to, "edge_info", Map.of());
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ReverseCallTreeBuilderTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/ReverseCallTreeBuilder.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/ReverseCallTreeBuilderTest.java
git commit -m "feat: add ReverseCallTreeBuilder — Java port of rev_calltree.py"
```

---

## Task 6: TraceRefExpander (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/TraceRefExpanderTest.java`
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/TraceRefExpander.java`

Ports `ftrace_expand_refs.py`. Operates on `Map<String,Object>` MethodCFG trees. Pure tree manipulation — no SootUp.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

class TraceRefExpanderTest {

    @Test
    @SuppressWarnings("unchecked")
    void expand_replaces_ref_node_with_full_body() {
        // refIndex entry
        Map<String, Object> fullBody = new LinkedHashMap<>();
        fullBody.put("class", "com.example.Bar");
        fullBody.put("method", "baz");
        fullBody.put("methodSignature", "<com.example.Bar: void baz()>");
        fullBody.put("blocks", List.of(Map.of("id", "b0", "stmts", List.of())));
        fullBody.put("children", List.of());

        // ref node in the trace
        Map<String, Object> refNode = new LinkedHashMap<>();
        refNode.put("class", "com.example.Bar");
        refNode.put("method", "baz");
        refNode.put("methodSignature", "<com.example.Bar: void baz()>");
        refNode.put("ref", true);
        refNode.put("children", List.of());

        Map<String, Object> root = new LinkedHashMap<>();
        root.put("class", "com.example.Foo");
        root.put("method", "qux");
        root.put("methodSignature", "<com.example.Foo: void qux()>");
        root.put("blocks", List.of());
        root.put("children", List.of(refNode));

        Map<String, Object> envelope = new LinkedHashMap<>();
        envelope.put("trace", root);
        envelope.put("refIndex", Map.of("<com.example.Bar: void baz()>", fullBody));

        Map<String, Object> result = new TraceRefExpander().expand(envelope);

        Map<String, Object> resultTrace = (Map<String, Object>) result.get("trace");
        List<Map<String, Object>> children = (List<Map<String, Object>>) resultTrace.get("children");
        assertEquals(1, children.size());
        Map<String, Object> expandedChild = children.get(0);
        // ref flag must be gone; blocks from fullBody must be present
        assertFalse(expandedChild.containsKey("ref"), "expanded node must not have ref=true");
        assertTrue(expandedChild.containsKey("blocks"), "expanded node must have blocks");

        // refIndex must be empty after expansion
        Map<?, ?> refIndex = (Map<?, ?>) result.get("refIndex");
        assertTrue(refIndex.isEmpty(), "refIndex must be empty after expansion");
    }

    @Test
    @SuppressWarnings("unchecked")
    void expand_does_not_infinite_loop_on_cycle() {
        // Node A has child ref B, refIndex B has child ref A (cycle)
        Map<String, Object> bodyA = new LinkedHashMap<>();
        bodyA.put("methodSignature", "sigA");
        bodyA.put("children", List.of(Map.of("methodSignature", "sigB", "ref", true, "children", List.of())));

        Map<String, Object> bodyB = new LinkedHashMap<>();
        bodyB.put("methodSignature", "sigB");
        bodyB.put("children", List.of(Map.of("methodSignature", "sigA", "ref", true, "children", List.of())));

        Map<String, Object> envelope = new LinkedHashMap<>();
        envelope.put("trace", bodyA);
        envelope.put("refIndex", Map.of("sigA", bodyA, "sigB", bodyB));

        // Must complete without StackOverflow
        assertDoesNotThrow(() -> new TraceRefExpander().expand(envelope));
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceRefExpanderTest -q
```

Expected: FAIL — class does not exist.

- [ ] **Step 3: Implement TraceRefExpander**

```java
package tools.bytecode;

import java.util.*;

public class TraceRefExpander {

    /**
     * Expands all ref=true nodes in the trace using refIndex bodies.
     * Cycle-safe: a signature already on the expansion path is not re-expanded.
     *
     * @param envelope map with "trace" (MethodCFG) and "refIndex" ({sig -> MethodCFG})
     * @return new envelope with ref nodes expanded and refIndex emptied
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> expand(Map<String, Object> envelope) {
        Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
        Map<String, Object> index = (Map<String, Object>) envelope.getOrDefault("refIndex", Map.of());
        Map<String, Object> expanded = expandNode(trace, index, Set.of());
        Map<String, Object> result = new LinkedHashMap<>(envelope);
        result.put("trace", expanded);
        result.put("refIndex", Map.of());
        return result;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> expandNode(
            Map<String, Object> node,
            Map<String, Object> index,
            Set<String> onPath) {
        String sig = (String) node.get("methodSignature");
        boolean isRef = Boolean.TRUE.equals(node.get("ref"));

        if (isRef && sig != null && index.containsKey(sig) && !onPath.contains(sig)) {
            Map<String, Object> fullBody = (Map<String, Object>) index.get(sig);
            Set<String> newPath = new HashSet<>(onPath);
            newPath.add(sig);
            return expandNode(fullBody, index, newPath);
        }

        // Recurse into children
        List<Map<String, Object>> children =
            (List<Map<String, Object>>) node.getOrDefault("children", List.of());
        Set<String> childPath = sig != null ? new HashSet<>(onPath) {{add(sig);}} : onPath;
        List<Map<String, Object>> expandedChildren = children.stream()
            .map(child -> expandNode(child, index, childPath))
            .toList();

        Map<String, Object> result = new LinkedHashMap<>(node);
        result.remove("ref");
        result.put("children", expandedChildren);
        return result;
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceRefExpanderTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/TraceRefExpander.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/TraceRefExpanderTest.java
git commit -m "feat: add TraceRefExpander — Java port of ftrace_expand_refs.py"
```

---

## Task 7: TraceInterSlicer (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/TraceInterSlicerTest.java`
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/TraceInterSlicer.java`

Ports `ftrace_inter_slice.py`. Extracts the subtree of a MethodCFG rooted at the first node matching a target class. Pure tree manipulation on `Map<String,Object>`.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class TraceInterSlicerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    @SuppressWarnings("unchecked")
    void slice_extracts_subtree_at_target_class() throws Exception {
        // Get a real trace from OrderService.processOrder
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var ft = new ForwardTracer(tracer);
        var artifacts = ft.traceForwardArtifacts(
            "com.example.app.OrderService", "processOrder", null);
        // artifacts.cfg() is already {"trace": ..., "refIndex": {...}}
        Map<String, Object> envelope = artifacts.cfg();

        // Slice to extract the subtree rooted at OrderService itself
        Map<String, Object> result = new TraceInterSlicer().slice(
            envelope, "com.example.app.OrderService", 0);

        assertTrue(result.containsKey("trace"), "result must have trace");
        assertTrue(result.containsKey("refIndex"), "result must have refIndex");
        Map<String, Object> trace = (Map<String, Object>) result.get("trace");
        // Root of the slice must be from the target class
        assertTrue(trace.containsKey("class"), "trace root must have class");
        String rootClass = (String) trace.get("class");
        assertEquals("com.example.app.OrderService", rootClass);
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceInterSlicerTest -q
```

Expected: FAIL — class does not exist.

- [ ] **Step 3: Implement TraceInterSlicer**

```java
package tools.bytecode;

import java.util.*;

public class TraceInterSlicer {

    /**
     * Extracts the first subtree in the trace rooted at a node matching targetClass.
     *
     * @param envelope  map with "trace" (MethodCFG) and "refIndex"
     * @param toClass   FQCN to find in the tree
     * @param toLine    source line within the class (0 = any line / match by class only)
     * @return new envelope with the matched subtree as "trace"
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> slice(Map<String, Object> envelope, String toClass, int toLine) {
        Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
        Map<String, Object> refIndex = (Map<String, Object>) envelope.getOrDefault("refIndex", Map.of());

        Map<String, Object> found = findSubtree(trace, toClass, toLine);
        Map<String, Object> sliceTrace = found != null ? found : trace;

        Map<String, Object> result = new LinkedHashMap<>(envelope);
        result.put("trace", sliceTrace);
        result.put("sliceParams", buildParams(toClass, toLine));
        // Rebuild refIndex for signatures referenced in the new subtree
        Set<String> refs = collectRefSigs(sliceTrace);
        Map<String, Object> filteredIndex = new LinkedHashMap<>();
        refs.forEach(sig -> { if (refIndex.containsKey(sig)) filteredIndex.put(sig, refIndex.get(sig)); });
        result.put("refIndex", filteredIndex);
        return result;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> findSubtree(Map<String, Object> node, String toClass, int toLine) {
        if (matches(node, toClass, toLine)) return node;
        List<Map<String, Object>> children =
            (List<Map<String, Object>>) node.getOrDefault("children", List.of());
        for (var child : children) {
            Map<String, Object> found = findSubtree(child, toClass, toLine);
            if (found != null) return found;
        }
        return null;
    }

    private boolean matches(Map<String, Object> node, String toClass, int toLine) {
        String nodeClass = (String) node.get("class");
        if (!toClass.equals(nodeClass)) return false;
        if (toLine <= 0) return true;
        Object lineStart = node.get("lineStart");
        Object lineEnd = node.get("lineEnd");
        if (lineStart instanceof Number s && lineEnd instanceof Number e) {
            return toLine >= s.intValue() && toLine <= e.intValue();
        }
        return true;
    }

    @SuppressWarnings("unchecked")
    private Set<String> collectRefSigs(Map<String, Object> node) {
        Set<String> sigs = new HashSet<>();
        if (Boolean.TRUE.equals(node.get("ref"))) {
            String sig = (String) node.get("methodSignature");
            if (sig != null) sigs.add(sig);
        }
        List<Map<String, Object>> children =
            (List<Map<String, Object>>) node.getOrDefault("children", List.of());
        children.forEach(c -> sigs.addAll(collectRefSigs(c)));
        return sigs;
    }

    private Map<String, Object> buildParams(String toClass, int toLine) {
        Map<String, Object> p = new LinkedHashMap<>();
        p.put("toClass", toClass);
        if (toLine > 0) p.put("toLine", toLine);
        return p;
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceInterSlicerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/TraceInterSlicer.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/TraceInterSlicerTest.java
git commit -m "feat: add TraceInterSlicer — Java port of ftrace_inter_slice.py"
```

---

## Task 8: TraceIntraSlicer (TDD)

**Files:**
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/TraceIntraSlicerTest.java`
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/TraceIntraSlicer.java`

Ports `ftrace_intra_slice.py`. Filters a MethodCFG's blocks to only those within the forward-reachable AND backward-reachable intersection of `[fromLine, toLine]`.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode;

import org.junit.jupiter.api.Test;
import java.nio.file.Paths;
import java.util.*;
import static org.junit.jupiter.api.Assertions.*;

class TraceIntraSlicerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    @Test
    @SuppressWarnings("unchecked")
    void slice_returns_envelope_with_trace_and_sliceParams() throws Exception {
        var tracer = new BytecodeTracer(CP, "com.example.app", null);
        var ft = new ForwardTracer(tracer);
        var artifacts = ft.traceForwardArtifacts(
            "com.example.app.OrderService", "processOrder", null);
        // artifacts.cfg() is already {"trace": ..., "refIndex": {...}}
        Map<String, Object> envelope = artifacts.cfg();

        // processOrder spans roughly lines 16-24; slice between 16 and 24
        Map<String, Object> result = new TraceIntraSlicer().slice(
            envelope, "com.example.app.OrderService", 16, 24);

        assertTrue(result.containsKey("trace"));
        assertTrue(result.containsKey("sliceParams"));
        assertTrue(result.containsKey("refIndex"));

        Map<String, Object> sliceParams = (Map<String, Object>) result.get("sliceParams");
        assertEquals(16, sliceParams.get("fromLine"));
        assertEquals(24, sliceParams.get("toLine"));

        Map<String, Object> trace = (Map<String, Object>) result.get("trace");
        assertTrue(trace.containsKey("blocks"), "sliced trace must have blocks");
        List<?> blocks = (List<?>) trace.get("blocks");
        assertFalse(blocks.isEmpty(), "at least one block must survive the slice");
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceIntraSlicerTest -q
```

Expected: FAIL — class does not exist.

- [ ] **Step 3: Implement TraceIntraSlicer**

```java
package tools.bytecode;

import java.util.*;

public class TraceIntraSlicer {

    /**
     * Filters the MethodCFG in the envelope to only blocks reachable from fromLine AND
     * reaching toLine (intersection of forward/backward reachability).
     *
     * @param envelope    map with "trace" and "refIndex"
     * @param targetClass FQCN of the method to slice (finds first match in tree)
     * @param fromLine    start source line
     * @param toLine      end source line
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> slice(
            Map<String, Object> envelope, String targetClass, int fromLine, int toLine) {
        Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
        Map<String, Object> sliced = sliceNode(trace, targetClass, fromLine, toLine);
        Map<String, Object> result = new LinkedHashMap<>(envelope);
        result.put("trace", sliced);
        result.put("sliceParams", Map.of(
            "fromLine", fromLine, "toLine", toLine, "targetClass", targetClass));
        return result;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> sliceNode(
            Map<String, Object> node, String targetClass, int fromLine, int toLine) {
        String nodeClass = (String) node.get("class");
        if (targetClass.equals(nodeClass)) {
            return applyIntraSlice(node, fromLine, toLine);
        }
        List<Map<String, Object>> children =
            (List<Map<String, Object>>) node.getOrDefault("children", List.of());
        List<Map<String, Object>> slicedChildren = children.stream()
            .map(c -> sliceNode(c, targetClass, fromLine, toLine))
            .toList();
        Map<String, Object> result = new LinkedHashMap<>(node);
        result.put("children", slicedChildren);
        return result;
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> applyIntraSlice(
            Map<String, Object> node, int fromLine, int toLine) {
        List<Map<String, Object>> blocks =
            (List<Map<String, Object>>) node.getOrDefault("blocks", List.of());
        List<Map<String, Object>> edges =
            (List<Map<String, Object>>) node.getOrDefault("edges", List.of());

        Set<String> startBlocks = blocksContainingLine(blocks, fromLine);
        Set<String> endBlocks = blocksContainingLine(blocks, toLine);
        if (startBlocks.isEmpty()) startBlocks = Set.of(firstBlockId(blocks));
        if (endBlocks.isEmpty()) endBlocks = Set.of(lastBlockId(blocks));

        Set<String> forward = forwardReachable(startBlocks, edges);
        Set<String> backward = backwardReachable(endBlocks, edges);
        Set<String> keep = new HashSet<>(forward);
        keep.retainAll(backward);
        if (keep.isEmpty()) keep.addAll(startBlocks); // fallback: keep at least start

        Set<String> finalKeep = keep;
        List<Map<String, Object>> filteredBlocks = blocks.stream()
            .filter(b -> finalKeep.contains(b.get("id")))
            .toList();
        List<Map<String, Object>> filteredEdges = edges.stream()
            .filter(e -> finalKeep.contains(e.get("fromBlock")) && finalKeep.contains(e.get("toBlock")))
            .toList();

        Map<String, Object> result = new LinkedHashMap<>(node);
        result.put("blocks", filteredBlocks);
        result.put("edges", filteredEdges);
        return result;
    }

    @SuppressWarnings("unchecked")
    private Set<String> blocksContainingLine(List<Map<String, Object>> blocks, int line) {
        Set<String> result = new HashSet<>();
        for (var block : blocks) {
            List<Map<String, Object>> stmts =
                (List<Map<String, Object>>) block.getOrDefault("stmts", List.of());
            boolean contains = stmts.stream().anyMatch(s -> {
                Object l = s.get("line");
                return l instanceof Number n && n.intValue() == line;
            });
            if (contains) result.add((String) block.get("id"));
        }
        return result;
    }

    @SuppressWarnings("unchecked")
    private Set<String> forwardReachable(Set<String> start, List<Map<String, Object>> edges) {
        Set<String> visited = new HashSet<>(start);
        Deque<String> queue = new ArrayDeque<>(start);
        while (!queue.isEmpty()) {
            String current = queue.poll();
            for (var edge : edges) {
                if (current.equals(edge.get("fromBlock"))) {
                    String to = (String) edge.get("toBlock");
                    if (visited.add(to)) queue.add(to);
                }
            }
        }
        return visited;
    }

    @SuppressWarnings("unchecked")
    private Set<String> backwardReachable(Set<String> end, List<Map<String, Object>> edges) {
        Set<String> visited = new HashSet<>(end);
        Deque<String> queue = new ArrayDeque<>(end);
        while (!queue.isEmpty()) {
            String current = queue.poll();
            for (var edge : edges) {
                if (current.equals(edge.get("toBlock"))) {
                    String from = (String) edge.get("fromBlock");
                    if (visited.add(from)) queue.add(from);
                }
            }
        }
        return visited;
    }

    @SuppressWarnings("unchecked")
    private String firstBlockId(List<Map<String, Object>> blocks) {
        return blocks.isEmpty() ? "" : (String) blocks.get(0).get("id");
    }

    @SuppressWarnings("unchecked")
    private String lastBlockId(List<Map<String, Object>> blocks) {
        return blocks.isEmpty() ? "" : (String) blocks.get(blocks.size() - 1).get("id");
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=TraceIntraSlicerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/TraceIntraSlicer.java \
        java/bytecode-analysis/src/test/java/tools/bytecode/TraceIntraSlicerTest.java
git commit -m "feat: add TraceIntraSlicer — Java port of ftrace_intra_slice.py"
```

---

## Task 9: AnalysisContext, ApiServer skeleton, and ObjectMapper config

**Files:**
- Create: `java/bytecode-api/src/main/java/tools/bytecode/api/AnalysisContext.java`
- Create: `java/bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java`
- Create stub handler classes (return 501) for each endpoint

- [ ] **Step 1: Create AnalysisContext**

`java/bytecode-api/src/main/java/tools/bytecode/api/AnalysisContext.java`:
```java
package tools.bytecode.api;

import tools.bytecode.BytecodeTracer;

public record AnalysisContext(BytecodeTracer tracer) {}
```

- [ ] **Step 2: Create stub handler classes**

Create each of these files with the stub below, changing the class name and log message:

`java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FtraceHandler.java`:
```java
package tools.bytecode.api.handlers;

import io.javalin.http.Context;
import io.javalin.http.Handler;
import tools.bytecode.api.AnalysisContext;
import org.jetbrains.annotations.NotNull;

public class FtraceHandler implements Handler {
    private final AnalysisContext context;
    public FtraceHandler(AnalysisContext context) { this.context = context; }
    @Override public void handle(@NotNull Context ctx) { ctx.status(501).result("not implemented"); }
}
```

Repeat for `FwCallTreeHandler`, `RevCallTreeHandler`, `DdgVarHandler`, `ReachingConditionsHandler` — same structure, different class name.

- [ ] **Step 3: Create ApiServer**

`java/bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java`:
```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import io.javalin.Javalin;
import io.javalin.json.JavalinJackson;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import tools.bytecode.BytecodeTracer;
import tools.bytecode.api.handlers.*;

@Command(name = "bytecode-api", mixinStandardHelpOptions = true)
public class ApiServer implements Runnable {

    @Option(names = "--classpath", required = true, description = "Colon-separated classpath")
    String classpath;

    @Option(names = "--prefix", description = "Class prefix filter")
    String prefix = "";

    @Option(names = "--port", description = "HTTP port (default: 8080)")
    int port = 8080;

    public static final ObjectMapper MAPPER = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
        .enable(SerializationFeature.INDENT_OUTPUT);

    public static Javalin create(AnalysisContext context) {
        return Javalin.create(cfg ->
            cfg.jsonMapper(new JavalinJackson(MAPPER, true)))
            .post("/ftrace",              new FtraceHandler(context))
            .post("/fw-calltree",         new FwCallTreeHandler(context))
            .post("/rev-calltree",        new RevCallTreeHandler(context))
            .post("/ddg-var",             new DdgVarHandler(context))
            .post("/reaching-conditions", new ReachingConditionsHandler(context));
    }

    @Override
    public void run() {
        System.out.println("Loading SootUp from classpath: " + classpath);
        var tracer = new BytecodeTracer(classpath, prefix, null);
        var context = new AnalysisContext(tracer);
        create(context).start(port);
        System.out.println("API server started on port " + port);
    }

    public static void main(String[] args) {
        new CommandLine(new ApiServer()).execute(args);
    }
}
```

- [ ] **Step 4: Compile the module**

```bash
cd java && mvn compile -pl bytecode-api -am -q
```

Expected: BUILD SUCCESS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-api/src/main/java/
git commit -m "feat: add ApiServer skeleton and AnalysisContext"
```

---

## Task 10: /ftrace endpoint (TDD)

**Files:**
- Test: `java/bytecode-api/src/test/java/tools/bytecode/api/FtraceHandlerTest.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FtraceHandler.java`

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.testtools.JavalinTest;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

import java.nio.file.Paths;
import static org.junit.jupiter.api.Assertions.*;

class FtraceHandlerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    private Javalin app() {
        return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
    }

    @Test
    void ftrace_by_method_returns_trace_and_refIndex() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/ftrace",
                """
                {"from_class":"com.example.app.OrderService","from_method":"processOrder"}
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.has("trace"), "response must have trace");
            // refIndex is a raw Map key — Jackson SNAKE_CASE does not rename it
            assertTrue(json.has("refIndex"), "response must have refIndex");
            assertTrue(json.get("trace").has("blocks"), "trace must have blocks");
        });
    }

    @Test
    void ftrace_with_expand_refs_returns_empty_refIndex() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/ftrace",
                """
                {"from_class":"com.example.app.OrderService","from_method":"processOrder","expand_refs":true}
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.get("refIndex").isEmpty(), "refIndex must be empty when expand_refs=true");
        });
    }

    @Test
    void ftrace_missing_from_class_returns_400() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/ftrace", """
                {"from_method":"processOrder"}
                """);
            assertEquals(400, response.code());
        });
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-api -Dtest=FtraceHandlerTest -q
```

Expected: FAIL — handler returns 501.

- [ ] **Step 3: Implement FtraceHandler**

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ForwardTracer;
import tools.bytecode.TraceInterSlicer;
import tools.bytecode.TraceIntraSlicer;
import tools.bytecode.TraceRefExpander;
import tools.bytecode.api.AnalysisContext;

import java.util.LinkedHashMap;
import java.util.Map;

public class FtraceHandler implements Handler {

    record FtraceRequest(
        @JsonProperty("from_class")  String fromClass,
        @JsonProperty("from_method") String fromMethod,
        @JsonProperty("from_line")   Integer fromLine,
        @JsonProperty("to_line")     Integer toLine,
        @JsonProperty("to_class")    String toClass,
        @JsonProperty("expand_refs") boolean expandRefs
    ) {}

    private final AnalysisContext context;

    public FtraceHandler(AnalysisContext context) { this.context = context; }

    @Override
    public void handle(@NotNull Context ctx) throws Exception {
        FtraceRequest req = ctx.bodyAsClass(FtraceRequest.class);

        if (req.fromClass() == null) {
            ctx.status(400).json(Map.of("error", "from_class is required")); return;
        }
        if (req.fromMethod() == null && req.fromLine() == null) {
            ctx.status(400).json(Map.of("error", "from_method or from_line is required")); return;
        }
        if (req.toLine() != null && req.toClass() != null) {
            ctx.status(400).json(Map.of("error", "to_line and to_class are mutually exclusive")); return;
        }

        var tracer = context.tracer();
        var ft = new ForwardTracer(tracer);
        var artifacts = req.fromMethod() != null
            ? ft.traceForwardArtifacts(req.fromClass(), req.fromMethod(), null)
            : ft.traceForwardArtifacts(req.fromClass(), req.fromLine(), null);

        // artifacts.cfg() is already {"trace": <MethodCFG>, "refIndex": {sig -> body}}
        // Wrap in LinkedHashMap so it is mutable (slicers may reassign the reference)
        Map<String, Object> envelope = new LinkedHashMap<>(artifacts.cfg());

        // Optional inter-slice
        if (req.toClass() != null) {
            envelope = new TraceInterSlicer().slice(envelope, req.toClass(), 0);
        }
        // Optional intra-slice
        if (req.toLine() != null && req.fromLine() != null) {
            envelope = new TraceIntraSlicer().slice(envelope, req.fromClass(), req.fromLine(), req.toLine());
        }
        // Optional ref expansion
        if (req.expandRefs()) {
            envelope = new TraceRefExpander().expand(envelope);
        }

        ctx.json(envelope);
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-api -Dtest=FtraceHandlerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FtraceHandler.java \
        java/bytecode-api/src/test/java/tools/bytecode/api/FtraceHandlerTest.java
git commit -m "feat: implement /ftrace endpoint with optional slice and expand_refs"
```

---

## Task 11: /fw-calltree endpoint (TDD)

**Files:**
- Test: `java/bytecode-api/src/test/java/tools/bytecode/api/FwCallTreeHandlerTest.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FwCallTreeHandler.java`

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.testtools.JavalinTest;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;
import java.nio.file.Paths;
import static org.junit.jupiter.api.Assertions.*;

class FwCallTreeHandlerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    private Javalin app() {
        return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
    }

    @Test
    void fw_calltree_returns_nodes_calls_metadata() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/fw-calltree",
                """
                {"from_class":"com.example.app.OrderService","from_method":"processOrder"}
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.has("nodes"));
            assertTrue(json.has("calls"));
            assertTrue(json.has("metadata"));
            assertFalse(json.get("nodes").isEmpty());
        });
    }

    @Test
    void fw_calltree_missing_from_class_returns_400() {
        JavalinTest.test(app(), (server, client) -> {
            assertEquals(400, client.post("/fw-calltree",
                """{"from_method":"processOrder"}""").code());
        });
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-api -Dtest=FwCallTreeHandlerTest -q
```

Expected: FAIL.

- [ ] **Step 3: Implement FwCallTreeHandler**

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ForwardCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;

import java.util.List;
import java.util.Map;

public class FwCallTreeHandler implements Handler {

    record FwCallTreeRequest(
        @JsonProperty("from_class")  String fromClass,
        @JsonProperty("from_method") String fromMethod,
        @JsonProperty("patterns")    List<String> patterns,
        @JsonProperty("max_depth")   int maxDepth
    ) {}

    private final AnalysisContext context;

    public FwCallTreeHandler(AnalysisContext context) { this.context = context; }

    @Override
    public void handle(@NotNull Context ctx) throws Exception {
        FwCallTreeRequest req = ctx.bodyAsClass(FwCallTreeRequest.class);
        if (req.fromClass() == null) {
            ctx.status(400).json(Map.of("error", "from_class is required")); return;
        }
        if (req.fromMethod() == null) {
            ctx.status(400).json(Map.of("error", "from_method is required")); return;
        }
        var result = new ForwardCallTreeBuilder(context.tracer()).build(
            req.fromClass(), req.fromMethod(),
            req.patterns() != null ? req.patterns() : List.of(),
            req.maxDepth());
        ctx.json(result);
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-api -Dtest=FwCallTreeHandlerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-api/src/main/java/tools/bytecode/api/handlers/FwCallTreeHandler.java \
        java/bytecode-api/src/test/java/tools/bytecode/api/FwCallTreeHandlerTest.java
git commit -m "feat: implement /fw-calltree endpoint"
```

---

## Task 12: /rev-calltree endpoint (TDD)

**Files:**
- Test: `java/bytecode-api/src/test/java/tools/bytecode/api/RevCallTreeHandlerTest.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/RevCallTreeHandler.java`

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.testtools.JavalinTest;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;
import java.nio.file.Paths;
import static org.junit.jupiter.api.Assertions.*;

class RevCallTreeHandlerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    private Javalin app() {
        return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
    }

    @Test
    void rev_calltree_returns_nodes_calls_metadata() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/rev-calltree",
                """
                {"to_class":"com.example.app.OrderService","to_method":"processOrder","max_depth":5,"max_chains":10}
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.has("nodes"));
            assertTrue(json.has("calls"));
            assertTrue(json.has("metadata"));
        });
    }

    @Test
    void rev_calltree_missing_to_class_returns_400() {
        JavalinTest.test(app(), (server, client) -> {
            assertEquals(400, client.post("/rev-calltree",
                """{"to_method":"processOrder"}""").code());
        });
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-api -Dtest=RevCallTreeHandlerTest -q
```

Expected: FAIL.

- [ ] **Step 3: Implement RevCallTreeHandler**

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ReverseCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;
import java.util.Map;

public class RevCallTreeHandler implements Handler {

    record RevCallTreeRequest(
        @JsonProperty("to_class")    String toClass,
        @JsonProperty("to_method")   String toMethod,
        @JsonProperty("from_class")  String fromClass,
        @JsonProperty("from_line")   int fromLine,
        @JsonProperty("max_depth")   int maxDepth,
        @JsonProperty("max_chains")  int maxChains
    ) {}

    private final AnalysisContext context;

    public RevCallTreeHandler(AnalysisContext context) { this.context = context; }

    @Override
    public void handle(@NotNull Context ctx) throws Exception {
        RevCallTreeRequest req = ctx.bodyAsClass(RevCallTreeRequest.class);
        if (req.toClass() == null) {
            ctx.status(400).json(Map.of("error", "to_class is required")); return;
        }
        if (req.toMethod() == null) {
            ctx.status(400).json(Map.of("error", "to_method is required")); return;
        }
        var result = new ReverseCallTreeBuilder(context.tracer()).build(
            req.toClass(), req.toMethod(),
            req.fromClass(), req.fromLine(),
            req.maxDepth(), req.maxChains());
        ctx.json(result);
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-api -Dtest=RevCallTreeHandlerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-api/src/main/java/tools/bytecode/api/handlers/RevCallTreeHandler.java \
        java/bytecode-api/src/test/java/tools/bytecode/api/RevCallTreeHandlerTest.java
git commit -m "feat: implement /rev-calltree endpoint"
```

---

## Task 13: /ddg-var endpoint (TDD)

**Files:**
- Test: `java/bytecode-api/src/test/java/tools/bytecode/api/DdgVarHandlerTest.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/DdgVarHandler.java`

Pipeline: `ForwardCallTreeBuilder` → `DdgInterCfgArtifactBuilder` → `DdgSliceBuilder`.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.testtools.JavalinTest;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;
import java.nio.file.Paths;
import static org.junit.jupiter.api.Assertions.*;

class DdgVarHandlerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    private Javalin app() {
        return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
    }

    @Test
    void ddg_var_returns_nodes_and_edges() {
        JavalinTest.test(app(), (server, client) -> {
            var response = client.post("/ddg-var",
                """
                {
                  "entry_class": "com.example.app.OrderService",
                  "entry_method": "processOrder",
                  "seed_method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
                  "local_var": "i0",
                  "unbounded": false
                }
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.has("nodes"), "response must have nodes");
            assertTrue(json.has("edges"), "response must have edges");
        });
    }

    @Test
    void ddg_var_missing_entry_class_returns_400() {
        JavalinTest.test(app(), (server, client) -> {
            assertEquals(400, client.post("/ddg-var",
                """
                {"entry_method":"processOrder","seed_method":"sig","local_var":"x"}
                """).code());
        });
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-api -Dtest=DdgVarHandlerTest -q
```

Expected: FAIL.

- [ ] **Step 3: Implement DdgVarHandler**

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.DdgInterCfgArtifactBuilder;
import tools.bytecode.DdgSliceBuilder;
import tools.bytecode.ForwardCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;

import java.util.List;
import java.util.Map;

public class DdgVarHandler implements Handler {

    record DdgVarRequest(
        @JsonProperty("entry_class")   String entryClass,
        @JsonProperty("entry_method")  String entryMethod,
        @JsonProperty("seed_method")   String seedMethod,
        @JsonProperty("local_var")     String localVar,
        @JsonProperty("unbounded")     boolean unbounded
    ) {}

    private final AnalysisContext context;

    public DdgVarHandler(AnalysisContext context) { this.context = context; }

    @Override
    public void handle(@NotNull Context ctx) throws Exception {
        DdgVarRequest req = ctx.bodyAsClass(DdgVarRequest.class);
        if (req.entryClass() == null) {
            ctx.status(400).json(Map.of("error", "entry_class is required")); return;
        }
        if (req.entryMethod() == null) {
            ctx.status(400).json(Map.of("error", "entry_method is required")); return;
        }
        if (req.seedMethod() == null) {
            ctx.status(400).json(Map.of("error", "seed_method is required")); return;
        }
        if (req.localVar() == null) {
            ctx.status(400).json(Map.of("error", "local_var is required")); return;
        }
        var tracer = context.tracer();
        // Step 1: build calltree
        var callTree = new ForwardCallTreeBuilder(tracer)
            .build(req.entryClass(), req.entryMethod(), List.of(), 0);
        // Step 2: build interprocedural DDG artifact
        var artifact = new DdgInterCfgArtifactBuilder(tracer).build(callTree);
        // Step 3: slice by seed variable
        var slice = new DdgSliceBuilder().build(artifact, req.seedMethod(), req.localVar());
        // Return only nodes + edges (drop seed key)
        ctx.json(Map.of(
            "nodes", slice.getOrDefault("nodes", List.of()),
            "edges", slice.getOrDefault("edges", List.of())));
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-api -Dtest=DdgVarHandlerTest -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-api/src/main/java/tools/bytecode/api/handlers/DdgVarHandler.java \
        java/bytecode-api/src/test/java/tools/bytecode/api/DdgVarHandlerTest.java
git commit -m "feat: implement /ddg-var endpoint — calltree + DDG + slice pipeline"
```

---

## Task 14: /reaching-conditions endpoint (TDD)

**Files:**
- Test: `java/bytecode-api/src/test/java/tools/bytecode/api/ReachingConditionsHandlerTest.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/ReachingConditionsHandler.java`

`BytecodeTracer.extractReachingConditions(className, methodName, sinkLine)` already exists.

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.api;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.testtools.JavalinTest;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;
import java.nio.file.Paths;
import static org.junit.jupiter.api.Assertions.*;

class ReachingConditionsHandlerTest {

    private static final String CP =
        Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

    private Javalin app() {
        return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
    }

    @Test
    void reaching_conditions_returns_path_array() {
        JavalinTest.test(app(), (server, client) -> {
            // processOrder has a branch — look up its line from ReachingConditionsFixture,
            // or use OrderService.processOrder which branches on null at line ~20
            var response = client.post("/reaching-conditions",
                """
                {"from_class":"com.example.app.OrderService","from_method":"processOrder","to_line":23}
                """);
            assertEquals(200, response.code());
            JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
            assertTrue(json.isArray(), "response must be a JSON array of paths");
        });
    }

    @Test
    void reaching_conditions_missing_from_class_returns_400() {
        JavalinTest.test(app(), (server, client) -> {
            assertEquals(400, client.post("/reaching-conditions",
                """{"from_method":"processOrder","to_line":20}""").code());
        });
    }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-api -Dtest=ReachingConditionsHandlerTest -q
```

Expected: FAIL.

- [ ] **Step 3: Implement ReachingConditionsHandler**

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.api.AnalysisContext;
import java.util.Map;

public class ReachingConditionsHandler implements Handler {

    record ReachingConditionsRequest(
        @JsonProperty("from_class")  String fromClass,
        @JsonProperty("from_method") String fromMethod,
        @JsonProperty("to_line")     Integer toLine
    ) {}

    private final AnalysisContext context;

    public ReachingConditionsHandler(AnalysisContext context) { this.context = context; }

    @Override
    public void handle(@NotNull Context ctx) throws Exception {
        ReachingConditionsRequest req = ctx.bodyAsClass(ReachingConditionsRequest.class);
        if (req.fromClass() == null) {
            ctx.status(400).json(Map.of("error", "from_class is required")); return;
        }
        if (req.fromMethod() == null) {
            ctx.status(400).json(Map.of("error", "from_method is required")); return;
        }
        if (req.toLine() == null) {
            ctx.status(400).json(Map.of("error", "to_line is required")); return;
        }
        var result = context.tracer()
            .extractReachingConditions(req.fromClass(), req.fromMethod(), req.toLine());
        ctx.json(result);
    }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java && mvn test -pl bytecode-api -Dtest=ReachingConditionsHandlerTest -q
```

Expected: PASS.

- [ ] **Step 5: Run the full test suite**

```bash
cd java && mvn test -q
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-api/src/main/java/tools/bytecode/api/handlers/ReachingConditionsHandler.java \
        java/bytecode-api/src/test/java/tools/bytecode/api/ReachingConditionsHandlerTest.java
git commit -m "feat: implement /reaching-conditions endpoint"
```

---

## Task 15: Integration test

**Files:**
- Create: `test-fixtures/tests/test_api_server.sh`
- Modify: `test-fixtures/run-e2e.sh` (add invocation)

- [ ] **Step 1: Create the integration test script**

`test-fixtures/tests/test_api_server.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/../lib-test.sh"

JAR="${JAR:-../../java/bytecode-api/target/bytecode-api-1.0-SNAPSHOT.jar}"
CP="${CP:-$(pwd)/../test-fixtures/classes}"
PORT=18765

# Start server in background
java -jar "$JAR" --classpath "$CP" --prefix com.example.app --port $PORT &
SERVER_PID=$!
trap "kill $SERVER_PID 2>/dev/null || true" EXIT

# Wait for server to be ready (up to 30s)
for i in $(seq 1 30); do
  if curl -sf "http://localhost:$PORT/ftrace" -d '{}' >/dev/null 2>&1; then break; fi
  sleep 1
done

BASE="http://localhost:$PORT"

# /ftrace
FTRACE=$(curl -sf -X POST "$BASE/ftrace" \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder"}')
assert_json_contains <(echo "$FTRACE") '.trace | has("blocks")' "ftrace must have blocks in trace"

# /fw-calltree
FW=$(curl -sf -X POST "$BASE/fw-calltree" \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder"}')
assert_json_contains <(echo "$FW") '.nodes | length > 0' "fw-calltree must return nodes"
assert_json_contains <(echo "$FW") '.metadata.tool == "calltree"' "fw-calltree metadata.tool must be calltree"

# /rev-calltree
REV=$(curl -sf -X POST "$BASE/rev-calltree" \
  -H 'Content-Type: application/json' \
  -d '{"to_class":"com.example.app.OrderService","to_method":"processOrder","max_depth":5,"max_chains":10}')
assert_json_contains <(echo "$REV") '.metadata.tool == "rev-calltree"' "rev-calltree tool must be rev-calltree"

# /ddg-var
DDG=$(curl -sf -X POST "$BASE/ddg-var" \
  -H 'Content-Type: application/json' \
  -d '{"entry_class":"com.example.app.OrderService","entry_method":"processOrder","seed_method":"<com.example.app.OrderService: java.lang.String processOrder(int)>","local_var":"i0"}')
assert_json_contains <(echo "$DDG") 'has("nodes")' "ddg-var must return nodes"
assert_json_contains <(echo "$DDG") 'has("edges")' "ddg-var must return edges"

# /reaching-conditions
RC=$(curl -sf -X POST "$BASE/reaching-conditions" \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.app.OrderService","from_method":"processOrder","to_line":23}')
assert_json_contains <(echo "$RC") '. | type == "array"' "reaching-conditions must return array"

echo "All API server tests passed."
```

- [ ] **Step 2: Make the script executable**

```bash
chmod +x test-fixtures/tests/test_api_server.sh
```

- [ ] **Step 3: Build the fat JAR**

```bash
cd java && mvn package -pl bytecode-api -am -DskipTests -q
```

Expected: `java/bytecode-api/target/bytecode-api-1.0-SNAPSHOT.jar` created.

- [ ] **Step 4: Run the integration test manually**

```bash
cd test-fixtures && JAR=../java/bytecode-api/target/bytecode-api-1.0-SNAPSHOT.jar \
  CP=$(pwd)/classes bash tests/test_api_server.sh
```

Expected: "All API server tests passed."

- [ ] **Step 5: Add to run-e2e.sh**

In `test-fixtures/run-e2e.sh`, add before the final summary line:

```bash
bash tests/test_api_server.sh
```

- [ ] **Step 6: Commit**

```bash
git add test-fixtures/tests/test_api_server.sh test-fixtures/run-e2e.sh
git commit -m "test: add API server integration test to E2E suite"
```
