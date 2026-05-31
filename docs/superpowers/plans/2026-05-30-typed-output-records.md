# Typed Output Records Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `Map<String, Object>` output shapes in Java builders with typed records. `kind` and `trapType` remain separate fields on `CfgEdge` — no format change, no Python reader updates.

**Architecture:** New `org.mojo.tools.bytecode.output` package holds all typed records. Each builder method's return type changes from `Map<String, Object>` (or containing maps) to the typed record. Jackson annotations on each record preserve the exact JSON key names the Python pipeline expects. `buildBlockTrace` keeps its internal mutable-map algorithm; typed records are built at the end.

**Tech Stack:** Java 21+ records, Jackson `@JsonProperty` / `@JsonNaming` / `@JsonInclude`, pytest, existing test-fixtures JARs.

---

## File Map

**Create:**
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgBlockStmt.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgBlock.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgEdge.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/TrapHandler.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/BlockTrace.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CallTreeNode.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CallTreeEdge.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/UsageEntry.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/MethodLineMap.java`
- `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/output/OutputRecordSerializationTest.java`

**Modify:**
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardCallTreeBuilder.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/UsagesBuilder.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/LineMapReporter.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/index/CfgBlockRowExtractor.java`
- `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardCallTreeBuilderTest.java`
- `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardTracerTest.java`

---

## Task 1: Create the `output` package — all typed records

**Files:** Create all 9 record files + 1 test file listed above.

### Annotation strategy

`BaseCommand.mapper` uses `PropertyNamingStrategies.SNAKE_CASE` globally. Records override this per-class with `@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)`, then use `@JsonProperty` only where the serialised key differs from the Java field name (keywords, underscores). Optional fields use `@JsonInclude(JsonInclude.Include.NON_NULL)` at class level.

- [ ] **Step 1: Write the failing serialisation test**

```java
// java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/output/OutputRecordSerializationTest.java
package org.mojo.tools.bytecode.output;

import static org.junit.jupiter.api.Assertions.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import org.junit.jupiter.api.Test;
import java.util.List;
import java.util.Map;

class OutputRecordSerializationTest {

  // Replicates BaseCommand.mapper exactly
  private final ObjectMapper mapper = new ObjectMapper()
      .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
      .enable(SerializationFeature.INDENT_OUTPUT);

  @Test
  void callTreeNode_preserves_camel_case_json_keys() throws Exception {
    var node = new CallTreeNode("java_method", "com.example.Foo", "bar",
        "<com.example.Foo: void bar()>", 10, 20, 11);
    String json = mapper.writeValueAsString(node);
    assertTrue(json.contains("\"node_type\""), "must have node_type key");
    assertTrue(json.contains("\"class\""), "must have class key");
    assertTrue(json.contains("\"method\""), "must have method key");
    assertTrue(json.contains("\"methodSignature\""), "must preserve camelCase");
    assertTrue(json.contains("\"lineStart\""), "must preserve camelCase");
    assertFalse(json.contains("\"class_name\""), "must not snake-case className field");
  }

  @Test
  void callTreeEdge_from_key_and_edge_info_key() throws Exception {
    var edge = new CallTreeEdge("<Foo: void a()>", "<Bar: void b()>", 42,
        Map.of(), null);
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"from\""), "must serialize as 'from'");
    assertTrue(json.contains("\"to\""), "must serialize as 'to'");
    assertTrue(json.contains("\"edge_info\""), "must serialize as 'edge_info'");
    assertFalse(json.contains("\"cycle\""), "null cycle must be absent");
  }

  @Test
  void callTreeEdge_cycle_present_when_true() throws Exception {
    var edge = new CallTreeEdge("<Foo: void a()>", "<Bar: void b()>", 42,
        Map.of(), Boolean.TRUE);
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"cycle\""));
  }

  @Test
  void cfgEdge_label_kind_trapType_absent_when_null() throws Exception {
    var edge = new CfgEdge("B0", "B1", null, null, null);
    String json = mapper.writeValueAsString(edge);
    assertFalse(json.contains("\"label\""), "null label must be absent");
    assertFalse(json.contains("\"kind\""), "null kind must be absent");
    assertFalse(json.contains("\"trapType\""), "null trapType must be absent");
    assertTrue(json.contains("\"fromBlock\""), "must preserve fromBlock");
    assertTrue(json.contains("\"toBlock\""), "must preserve toBlock");
  }

  @Test
  void cfgEdge_trap_edge_has_separate_kind_and_trapType() throws Exception {
    var edge = new CfgEdge("B0", "B3", null, "trap", "java.lang.IOException");
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"kind\" : \"trap\""));
    assertTrue(json.contains("\"trapType\" : \"java.lang.IOException\""));
  }

  @Test
  void usageEntry_method_signature_key() throws Exception {
    var entry = new UsageEntry("com.Foo", "bar", "<com.Foo: void bar()>", 10, "invoke");
    String json = mapper.writeValueAsString(entry);
    assertTrue(json.contains("\"class\""), "must have class key");
    assertTrue(json.contains("\"method_signature\""), "must have method_signature key");
    assertFalse(json.contains("\"method_sig\""), "must not use wrong key");
  }

  @Test
  void trapHandler_has_covered_blocks_and_handler_blocks() throws Exception {
    var trap = new TrapHandler("B3", "java.lang.Exception",
        List.of("B0", "B1"), List.of("B3", "B4"));
    String json = mapper.writeValueAsString(trap);
    assertTrue(json.contains("\"handler\""));
    assertTrue(json.contains("\"type\""));
    assertTrue(json.contains("\"coveredBlocks\""));
    assertTrue(json.contains("\"handlerBlocks\""));
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=OutputRecordSerializationTest -q 2>&1 | tail -20
```
Expected: compilation failure — classes don't exist yet.

- [ ] **Step 3: Create CfgBlockStmt**

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgBlockStmt.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CfgBlockStmt(
    @JsonProperty("stmtId") String stmtId,
    @JsonProperty("line") int line
) {}
```

- [ ] **Step 4: Create CfgEdge**

`kind` and `trapType` remain separate fields, exactly matching the current Map output.

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgEdge.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CfgEdge(
    @JsonProperty("fromBlock") String fromBlock,
    @JsonProperty("toBlock") String toBlock,
    @JsonProperty("label") String label,
    @JsonProperty("kind") String kind,
    @JsonProperty("trapType") String trapType
) {}
```

- [ ] **Step 5: Create CfgBlock**

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgBlock.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CfgBlock(
    @JsonProperty("id") String id,
    @JsonProperty("stmts") List<CfgBlockStmt> stmts
) {}
```

- [ ] **Step 6: Create TrapHandler**

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/TrapHandler.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record TrapHandler(
    @JsonProperty("handler") String handler,
    @JsonProperty("type") String type,
    @JsonProperty("coveredBlocks") List<String> coveredBlocks,
    @JsonProperty("handlerBlocks") List<String> handlerBlocks
) {}
```

- [ ] **Step 7: Create BlockTrace**

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/BlockTrace.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record BlockTrace(
    @JsonProperty("blocks") List<CfgBlock> blocks,
    @JsonProperty("edges") List<CfgEdge> edges,
    @JsonProperty("traps") List<TrapHandler> traps
) {}
```

- [ ] **Step 8: Create CallTreeNode**

The existing JSON has `"node_type"` (snake) and `"class"` (Java keyword), but all others are camelCase.

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CallTreeNode.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CallTreeNode(
    @JsonProperty("node_type") String nodeType,
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    int lineStart,
    int lineEnd,
    int sourceLineCount
) {}
```

- [ ] **Step 9: Create CallTreeEdge**

The existing JSON has `"from"` (keyword), `"edge_info"` (snake). `cycle` is only present when `true`.

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CallTreeEdge.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.Map;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CallTreeEdge(
    @JsonProperty("from") String fromSig,
    String to,
    int callSiteLine,
    @JsonProperty("edge_info") Map<String, Object> edgeInfo,
    Boolean cycle
) {}
```

- [ ] **Step 10: Create UsageEntry**

The existing JSON has `"class"` (keyword) and `"method_signature"` (snake).

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/UsageEntry.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record UsageEntry(
    @JsonProperty("class") String className,
    String method,
    @JsonProperty("method_signature") String methodSig,
    int line,
    String kind
) {}
```

- [ ] **Step 11: Create MethodLineMap**

```java
// java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/MethodLineMap.java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.Map;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record MethodLineMap(
    String method,
    String signature,
    int lineStart,
    int lineEnd,
    int stmtCount,
    int sourceLines,
    Map<Integer, Integer> lineMap
) {}
```

- [ ] **Step 12: Run the serialisation test**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=OutputRecordSerializationTest -q 2>&1 | tail -20
```
Expected: all 7 tests PASS.

- [ ] **Step 13: Commit**

```bash
cd java && git add bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/ \
    bytecode-analysis/src/test/java/org/mojo/tools/bytecode/output/
git commit -m "feat(output): add typed output record package with Jackson annotation tests"
```

---

## Task 2: Wire CallTreeNode and CallTreeEdge into ForwardCallTreeBuilder

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardCallTreeBuilder.java`
- Modify: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardCallTreeBuilderTest.java`

- [ ] **Step 1: Update ForwardCallTreeBuilderTest — write failing assertions first**

Replace the test's Map-based node and call assertions with typed record assertions. The `build` method's top-level return stays `Map<String, Object>` (it also holds `metadata`), but `nodes` becomes `Map<String, CallTreeNode>` and `calls` becomes `List<CallTreeEdge>`.

```java
// In ForwardCallTreeBuilderTest.java — update build_returns_nodes_calls_and_metadata:
import org.mojo.tools.bytecode.output.CallTreeNode;
import org.mojo.tools.bytecode.output.CallTreeEdge;

@Test
@SuppressWarnings("unchecked")
void build_returns_nodes_calls_and_metadata() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var builder = new ForwardCallTreeBuilder(tracer);
    Map<String, Object> result =
        builder.build("com.example.app.OrderService", "processOrder", List.of(), 0);

    assertTrue(result.containsKey("nodes"));
    assertTrue(result.containsKey("calls"));
    assertTrue(result.containsKey("metadata"));

    Map<String, CallTreeNode> nodes = (Map<String, CallTreeNode>) result.get("nodes");
    assertFalse(nodes.isEmpty());

    String rootSig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
    assertTrue(nodes.containsKey(rootSig), "nodes must contain root sig");

    CallTreeNode rootNode = nodes.get(rootSig);
    assertEquals("java_method", rootNode.nodeType());
    assertEquals("com.example.app.OrderService", rootNode.className());
    assertEquals("processOrder", rootNode.method());

    List<CallTreeEdge> calls = (List<CallTreeEdge>) result.get("calls");
    assertFalse(calls.isEmpty(), "processOrder must produce at least one call edge");
    assertEquals(rootSig, calls.get(0).fromSig());

    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("calltree", metadata.get("tool"));
}
```

- [ ] **Step 2: Run updated test to verify it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardCallTreeBuilderTest -q 2>&1 | tail -20
```
Expected: compilation error — `rootNode.nodeType()` doesn't exist yet on the Map.

- [ ] **Step 3: Update ForwardCallTreeBuilder to use typed records**

Change `buildNode` to return `CallTreeNode`, `buildCall` to return `CallTreeEdge`, update `traverse` signature, update `build` to assemble typed collections.

```java
// ForwardCallTreeBuilder.java — change these methods:

import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;

public Map<String, Object> build(
    String fromClass, String fromMethod, List<String> patterns, int maxDepth) {
  var method = tracer.resolveMethodByName(fromClass, fromMethod);
  String rootSig = method.getSignature().toString();
  List<Pattern> compiled = patterns.stream().map(Pattern::compile).toList();

  Map<String, CallTreeNode> nodes = new LinkedHashMap<>();
  List<CallTreeEdge> calls = new ArrayList<>();
  traverse(rootSig, compiled, new HashSet<>(), new LinkedHashSet<>(), nodes, calls, 0, maxDepth);

  Map<String, Object> metadata = new LinkedHashMap<>();
  metadata.put("tool", "calltree");
  metadata.put("entryClass", fromClass);
  metadata.put("entryMethod", fromMethod);
  metadata.put("root", rootSig);

  return Map.of("nodes", nodes, "calls", calls, "metadata", metadata);
}

private void traverse(
    String sig,
    List<Pattern> patterns,
    Set<String> visited,
    Set<String> onPath,
    Map<String, CallTreeNode> nodes,
    List<CallTreeEdge> calls,
    int depth,
    int maxDepth) {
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
        traverse(site.sig(), patterns, visited, onPath, nodes, calls, depth + 1, maxDepth);
      }
    }
    onPath.remove(sig);
  } catch (Exception e) {
    // callee not resolvable — skip
  }
}

private CallTreeNode buildNode(String sig, SootMethod method) {
  String className = extractClassName(sig);
  String methodName = extractMethodName(sig);
  int lineStart = -1;
  int lineEnd = -1;
  if (method.hasBody()) {
    var analyzer = new StmtAnalyzer();
    var stmts = method.getBody().getStmtGraph().getNodes();
    lineStart = analyzer.minLine(stmts);
    lineEnd = analyzer.maxLine(stmts);
  }
  int sourceLineCount = lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0;
  return new CallTreeNode("java_method", className, methodName, sig,
      lineStart, lineEnd, sourceLineCount);
}

private CallTreeEdge buildCall(String from, String to, int callSiteLine, boolean cycle) {
  return new CallTreeEdge(from, to, callSiteLine, Map.of(), cycle ? Boolean.TRUE : null);
}
```

- [ ] **Step 4: Add import for CallTreeNode and CallTreeEdge, remove unused Map imports**

At the top of `ForwardCallTreeBuilder.java`, add:
```java
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;
```

Remove `LinkedHashMap` from node/call usage if no longer needed for those (keep it for `metadata` and `nodes` map). Adjust `import java.util.*` as needed.

- [ ] **Step 5: Run tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardCallTreeBuilderTest,OutputRecordSerializationTest -q 2>&1 | tail -20
```
Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
cd java && git add bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardCallTreeBuilder.java \
    bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardCallTreeBuilderTest.java
git commit -m "feat(calltree): type ForwardCallTreeBuilder output with CallTreeNode and CallTreeEdge records"
```

---

## Task 3: Wire UsageEntry into UsagesBuilder

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/UsagesBuilder.java`
- Modify: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/UsagesBuilderTest.java`

- [ ] **Step 1: Check existing UsagesBuilderTest**

Read the file to understand what assertions currently look like:
```bash
cat java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/UsagesBuilderTest.java
```

- [ ] **Step 2: Update UsagesBuilderTest with typed assertions**

Find the test that accesses `usages` list entries and replaces Map access with `UsageEntry` record access. The outer `buildUsages` return stays `Map<String, Object>` (it contains `usages` list and `metadata`). The inner list changes from `List<Map<String, Object>>` to `List<UsageEntry>`.

```java
import org.mojo.tools.bytecode.output.UsageEntry;

// In existing test body, change:
// List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
// Map<String, Object> entry = usages.get(0);
// assertEquals("invoke", entry.get("kind"));

// To:
@SuppressWarnings("unchecked")
List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
UsageEntry entry = usages.get(0);
assertEquals("invoke", entry.kind());
assertEquals("com.example.app.OrderService", entry.className());
```

- [ ] **Step 3: Run test to confirm it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=UsagesBuilderTest -q 2>&1 | tail -10
```

- [ ] **Step 4: Update UsagesBuilder.entry to return UsageEntry**

```java
// UsagesBuilder.java
import org.mojo.tools.bytecode.output.UsageEntry;

private UsageEntry entry(String cls, String method, String sig, int line, String kind) {
  return new UsageEntry(cls, method, sig, line, kind);
}
```

The `buildUsages` method collects `usages` into `List<UsageEntry>`. Update the local variable type accordingly:
```java
List<UsageEntry> usages = new ArrayList<>();
// ... usages.add(entry(...)) ...
return Map.of("usages", usages, "metadata", metadata);
```

Remove unused `LinkedHashMap` / `Map` imports for the entry construction if no longer needed.

- [ ] **Step 5: Run tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=UsagesBuilderTest -q 2>&1 | tail -10
```
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd java && git add bytecode-analysis/src/main/java/org/mojo/tools/bytecode/UsagesBuilder.java \
    bytecode-analysis/src/test/java/org/mojo/tools/bytecode/UsagesBuilderTest.java
git commit -m "feat(usages): type UsagesBuilder output with UsageEntry record"
```

---

## Task 4: Wire MethodLineMap into LineMapReporter

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/LineMapReporter.java`
- Modify: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/LineMapReporterTest.java`

- [ ] **Step 1: Check existing LineMapReporterTest**

```bash
cat java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/LineMapReporterTest.java
```

- [ ] **Step 2: Update LineMapReporterTest with typed assertions**

The outer `dumpLineMap` return stays `Map<String, Object>` (it contains `class`, `methodCount`, `methods`). The `methods` list changes from `List<Map<String, Object>>` to `List<MethodLineMap>`.

```java
import org.mojo.tools.bytecode.output.MethodLineMap;

// Change assertion block:
@SuppressWarnings("unchecked")
List<MethodLineMap> methods = (List<MethodLineMap>) result.get("methods");
assertFalse(methods.isEmpty());
MethodLineMap first = methods.get(0);
assertNotNull(first.method());
assertTrue(first.lineStart() > 0);
assertNotNull(first.lineMap());
assertFalse(first.lineMap().isEmpty());
```

- [ ] **Step 3: Run test to confirm it fails**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=LineMapReporterTest -q 2>&1 | tail -10
```

- [ ] **Step 4: Update LineMapReporter.buildMethodLineMap to return MethodLineMap**

```java
import org.mojo.tools.bytecode.output.MethodLineMap;

private MethodLineMap buildMethodLineMap(SootMethod method) {
  Body body = method.getBody();
  StmtGraph<?> graph = body.getStmtGraph();
  List<Stmt> nodes = new ArrayList<>(graph.getNodes());
  Map<Integer, Integer> lineCounts =
      nodes.stream()
          .collect(Collectors.toMap(stmtAnalyzer::stmtLine, s -> 1, Integer::sum, TreeMap::new));
  int minLine = stmtAnalyzer.minLine(nodes);
  int maxLine = stmtAnalyzer.maxLine(nodes);
  return new MethodLineMap(
      method.getName(),
      method.getSignature().toString(),
      minLine,
      maxLine,
      nodes.size(),
      lineCounts.size(),
      lineCounts);
}
```

Update `dumpLineMap` to use `List<MethodLineMap>`:
```java
List<MethodLineMap> methods =
    clazz.getMethods().stream()
        .filter(SootMethod::hasBody)
        .map(this::buildMethodLineMap)
        .collect(Collectors.toList());
```

- [ ] **Step 5: Run tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=LineMapReporterTest -q 2>&1 | tail -10
```
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd java && git add bytecode-analysis/src/main/java/org/mojo/tools/bytecode/LineMapReporter.java \
    bytecode-analysis/src/test/java/org/mojo/tools/bytecode/LineMapReporterTest.java
git commit -m "feat(linemap): type LineMapReporter output with MethodLineMap record"
```

---

## Task 5: Wire BlockTrace into ForwardTracer; merge kind+trapType; update CfgBlockRowExtractor

This is the most complex task. `buildBlockTrace` uses mutable maps internally (mutating `handlerBlocks`, `coveredBlocks` in place). The strategy: keep the internal algorithm unchanged; at the very end, convert the assembled maps to typed records. Merge `kind="trap"` + `trapType="X"` → `kind="trap:X"` at the conversion point.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/index/CfgBlockRowExtractor.java`
- Modify: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardTracerTest.java`

- [ ] **Step 1: Update ForwardTracerTest — write typed assertions**

Find all usages of `Map<String, Object> result = ft.buildBlockTrace(...)` in `ForwardTracerTest.java`. Replace with `BlockTrace result = ft.buildBlockTrace(...)` and use typed field access.

```java
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgBlock;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;

// In returnsBlocksAndEdgesKeys:
BlockTrace result = ft.buildBlockTrace(processOrderMethod);
assertFalse(result.blocks().isEmpty(), "should have at least one block");
assertNotNull(result.edges());
assertNotNull(result.traps());
assertFalse(result.blocks().get(0).id().isEmpty(), "each block should have an id");
assertFalse(result.blocks().get(0).stmts().isEmpty(), "each block should have stmts");

// In blocksHaveHeadStmtIdAsBlockId:
BlockTrace result = ft.buildBlockTrace(processOrderMethod);
for (CfgBlock block : result.blocks()) {
    String blockId = block.id();
    assertFalse(block.stmts().isEmpty(), "block must have statements");
    assertEquals(block.stmts().get(0).stmtId(), blockId, "block id must equal head stmt id");
    assertTrue(blockId.contains("#s"), "block id must be a stmtId (contains #s)");
}

// In edgesReferenceValidBlockIds:
BlockTrace result = ft.buildBlockTrace(processOrderMethod);
Set<String> blockIds = result.blocks().stream()
    .map(CfgBlock::id).collect(java.util.stream.Collectors.toSet());
for (CfgEdge edge : result.edges()) {
    assertTrue(blockIds.contains(edge.fromBlock()),
        "edge fromBlock must reference a real block");
    assertTrue(blockIds.contains(edge.toBlock()),
        "edge toBlock must reference a real block");
}
```

Also add a new test to verify trap edges have both `kind` and `trapType` as separate fields (using the `handleException` method that the existing `BuildBlockTrace.HandlesExceptions` nested class already sets up):

```java
// In the HandlesExceptions nested class — add:
@Test
void trapEdgesHaveSeparateKindAndTrapType() {
    ForwardTracer ft = new ForwardTracer(
        new BytecodeTracer(
            Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
            "com.example.app", null));
    BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);
    List<CfgEdge> trapEdges = result.edges().stream()
        .filter(e -> "trap".equals(e.kind()))
        .toList();
    assertFalse(trapEdges.isEmpty(), "method with try-catch must have trap edges");
    CfgEdge trapEdge = trapEdges.get(0);
    assertEquals("trap", trapEdge.kind());
    assertNotNull(trapEdge.trapType(), "trap edge must have trapType");
    assertFalse(trapEdge.trapType().isBlank());
}
```

- [ ] **Step 2: Run ForwardTracerTest to confirm failures**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardTracerTest -q 2>&1 | tail -20
```
Expected: compilation errors — `buildBlockTrace` still returns `Map<String, Object>`.

- [ ] **Step 3: Change buildBlockTrace return type and add conversion at end**

In `ForwardTracer.java`, change the method signature and add the conversion just before the current `return result;` (line ~521). **Do not change any of the internal algorithm logic above that point.**

```java
// Add imports at top:
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgBlock;
import org.mojo.tools.bytecode.output.CfgBlockStmt;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;

// Change signature:
public BlockTrace buildBlockTrace(SootMethod method) {
  // ... all existing internal logic unchanged ...

  // Replace the final `result.put("traps", ...); return result;` with:
  // Convert to typed records:
  List<CfgBlock> typedBlocks = blockList.stream()
      .map(m -> {
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> rawStmts = (List<Map<String, Object>>) m.get("stmts");
        List<CfgBlockStmt> stmts = rawStmts.stream()
            .map(s -> new CfgBlockStmt(
                (String) s.get("stmtId"),
                ((Number) s.get("line")).intValue()))
            .toList();
        return new CfgBlock((String) m.get("id"), stmts);
      })
      .toList();

  List<CfgEdge> typedEdges = edgeList.stream()
      .map(m -> new CfgEdge(
          (String) m.get("fromBlock"),
          (String) m.get("toBlock"),
          (String) m.get("label"),
          (String) m.get("kind"),
          (String) m.get("trapType")))
      .toList();

  List<TrapHandler> typedTraps = trapsMap.values().stream()
      .map(m -> {
        @SuppressWarnings("unchecked")
        List<String> covered = (List<String>) m.get("coveredBlocks");
        @SuppressWarnings("unchecked")
        List<String> handlerBlocks = (List<String>) m.get("handlerBlocks");
        return new TrapHandler(
            (String) m.get("handler"),
            (String) m.get("type"),
            new ArrayList<>(covered),
            handlerBlocks != null ? new ArrayList<>(handlerBlocks) : List.of());
      })
      .toList();

  return new BlockTrace(typedBlocks, typedEdges, typedTraps);
}
```

Also remove the now-unused `result` Map at the end of `buildBlockTrace` (the `Map<String, Object> result = new LinkedHashMap<>()` can stay for the internal `succMap` computation, but the final `return result` is replaced).

- [ ] **Step 4: Update buildMethodCFG which calls buildBlockTrace**

In `ForwardTracer.java`, find `buildMethodCFG` which calls `buildBlockTrace` and uses the result. Currently it does:
```java
Map<String, Object> blockInfo = buildBlockTrace(method);
// ... accesses blockInfo.get("blocks"), blockInfo.get("edges"), blockInfo.get("traps") ...
```

Read lines ~140-170 of ForwardTracer.java to find the exact usage, then update to use the typed record:
```java
BlockTrace blockInfo = buildBlockTrace(method);
// blockInfo.blocks(), blockInfo.edges(), blockInfo.traps()
```

Look for any downstream code in `buildMethodCFG` that iterates these as maps and update to use record fields.

- [ ] **Step 5: Update CfgBlockRowExtractor to use typed record**

`CfgBlockRowExtractor` calls `buildBlockTrace` and accesses edges and traps as `List<Map<String, Object>>`. Update to use `BlockTrace`:

```java
// CfgBlockRowExtractor.java
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;

public List<List<String>> cfgBlockEdgeRows(SootMethod method) {
  if (!method.hasBody()) return List.of();
  String sig = method.getSignature().toString();
  BlockTrace trace = forwardTracer.buildBlockTrace(method);
  List<List<String>> rows = new ArrayList<>();
  for (CfgEdge edge : trace.edges()) {
    String kind = edge.kind() != null ? edge.kind() : "normal";
    String label = edge.label() != null ? edge.label() : "";
    rows.add(List.of(
        UUID.randomUUID().toString(),
        sig,
        edge.fromBlock(),
        edge.toBlock(),
        kind,
        label));
  }
  return rows;
}

public List<List<String>> cfgTrapRows(SootMethod method) {
  if (!method.hasBody()) return List.of();
  String sig = method.getSignature().toString();
  BlockTrace trace = forwardTracer.buildBlockTrace(method);
  List<List<String>> rows = new ArrayList<>();
  for (TrapHandler trap : trace.traps()) {
    rows.add(List.of(
        UUID.randomUUID().toString(),
        sig,
        trap.type(),
        trap.handler()));
  }
  return rows;
}

public List<List<String>> cfgTrapCoversRows(SootMethod method) {
  if (!method.hasBody()) return List.of();
  String sig = method.getSignature().toString();
  BlockTrace trace = forwardTracer.buildBlockTrace(method);
  List<List<String>> rows = new ArrayList<>();
  for (TrapHandler trap : trace.traps()) {
    String handlerId = trap.handler();
    for (String coveredBlockId : trap.coveredBlocks()) {
      rows.add(List.of(UUID.randomUUID().toString(), sig, handlerId, coveredBlockId));
    }
  }
  return rows;
}
```

Remove all `@SuppressWarnings("unchecked")` annotations (no longer needed) and the unused `Map` import.

- [ ] **Step 6: Run all affected tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest="ForwardTracerTest,OutputRecordSerializationTest" -q 2>&1 | tail -30
```
Expected: all PASS.

- [ ] **Step 7: Run the full Java test suite**

```bash
cd java && mvn test -q 2>&1 | tail -30
```
Expected: all tests PASS (including CfgBlockRowExtractor integration test if one exists).

- [ ] **Step 8: Commit**

```bash
cd java && git add bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java \
    bytecode-analysis/src/main/java/org/mojo/tools/bytecode/index/CfgBlockRowExtractor.java \
    bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ForwardTracerTest.java
git commit -m "feat(cfg): type buildBlockTrace output with BlockTrace record; merge trap kind+trapType"
```

---

## Verification

```bash
# Java
cd java && mvn test -q
# Expected: BUILD SUCCESS

# E2E (if available)
cd test-fixtures && bash run-e2e.sh
```

---

## Notes

- Python readers (`xtrace_types.py`, `cfg_root.py`) are unchanged — `kind` and `trapType` remain separate, matching the current JSON format.
- `DdgSlice` and `ReverseCallTreeBuilder` shapes are not covered here — they can follow the same pattern in a subsequent pass.
- `BidirectionalCallTreeBuilder` wraps `ForwardCallTreeBuilder` and `ReverseCallTreeBuilder` — once both are typed, its output map types can be tightened too.
