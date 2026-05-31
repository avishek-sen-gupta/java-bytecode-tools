# Eliminate Map<String, Object> — Typed Output Records (Phase 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace every `Map<String, Object>` in production Java with typed records, eliminating raw maps at all API and internal boundaries.

**Architecture:** Work bottom-up from leaf utilities (StmtAnalyzer) through the analysis pipeline (FrameBuilder, IntraproceduralSlicer) to builders (DDG, CFG) and CLI output. Each task is independently committable. Intentional exceptions: `ValueToMap`, `JimpleStmtJsonSerializer`, `DdgNode.leftOp/rightOp/invokeExpr/returnOp` (dynamic Jimple AST shapes), and all `metadata` fields on `CallTree`/`UsagesBuilder` (legitimately variable per command).

**Tech Stack:** Java 21 records, Jackson 2.x (`@JsonNaming`, `@JsonProperty`, `@JsonInclude`), JUnit 5, Maven.

---

## New files — all in `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/`

| File | Purpose |
|---|---|
| `StmtDetail.java` | One Jimple statement with optional call/branch fields |
| `SourceLine.java` | Deduplicated source line (from `deduplicateToSourceLines`) |
| `TracePath.java` | One path in an intraprocedural slice |
| `MethodTrace.java` | One method's contribution to a slice |
| `IntraTrace.java` | Full result of `IntraproceduralSlicer.trace` |
| `LineMapOutput.java` | Result of `LineMapReporter.dumpLineMap` |
| `SliceSeed.java` | DDG slice seed (`method` + `local_var`) |
| `SliceEndpoint.java` | One end of a DDG slice edge (`method` + `stmtId`) |
| `SliceEdgeInfo.java` | DDG edge metadata (`kind`, optional `field`) |
| `SliceEdge.java` | Full DDG slice edge |
| `SliceNode.java` | DDG slice node |
| `DdgSlice.java` | Full result of `DdgSliceBuilder.build` |
| `CfgChild.java` | A callee reference in a `MethodCfg` children list |
| `MethodCfg.java` | Full result of `ForwardTracer.buildMethodCFG` |

New files in `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/`:

| File | Purpose |
|---|---|
| `SymbolEntry.java` | Name, type, scope range |
| `ResolvedCall.java` | Resolved method call (declaring type, signature, return type) |
| `CallEntry.java` | Call site (line, col, name, optional resolved info) |
| `MethodEntry.java` | Method with its symbols and calls |
| `ClassSymbols.java` | Top-level class symbol result |

---

## Task 1: `StmtDetail` + `SourceLine` records; update `StmtAnalyzer`

**Files:**
- Create: `output/StmtDetail.java`
- Create: `output/SourceLine.java`
- Modify: `StmtAnalyzer.java`
- Test: `src/test/java/org/mojo/tools/bytecode/StmtAnalyzerTest.java`

- [ ] **Step 1: Write failing tests**

In `StmtAnalyzerTest.java`, add to the existing test class:

```java
import org.mojo.tools.bytecode.output.StmtDetail;
import org.mojo.tools.bytecode.output.SourceLine;

@Test
void buildStmtDetails_returns_typed_records() {
    // Use existing test fixture setup (see StmtAnalyzerTest for BytecodeTracer setup)
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var method = tracer.resolveMethodByName("com.example.app.OrderService", "processOrder");
    var stmts = new ArrayList<>(method.getBody().getStmtGraph().getNodes());
    var analyzer = new StmtAnalyzer();
    List<StmtDetail> details = analyzer.buildStmtDetails(stmts);
    assertFalse(details.isEmpty());
    StmtDetail first = details.get(0);
    assertTrue(first.line() > 0);
    assertNotNull(first.jimple());
}

@Test
void deduplicateToSourceLines_returns_typed_records() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var method = tracer.resolveMethodByName("com.example.app.OrderService", "processOrder");
    var stmts = new ArrayList<>(method.getBody().getStmtGraph().getNodes());
    var analyzer = new StmtAnalyzer();
    List<StmtDetail> details = analyzer.buildStmtDetails(stmts);
    List<SourceLine> lines = analyzer.deduplicateToSourceLines(details);
    assertFalse(lines.isEmpty());
    assertTrue(lines.stream().allMatch(l -> l.line() > 0));
}
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=StmtAnalyzerTest -q 2>&1 | tail -5
```

Expected: compile error (`StmtDetail`, `SourceLine` not found).

- [ ] **Step 3: Create `StmtDetail.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record StmtDetail(
    int line,
    String jimple,
    String callTarget,
    int callArgCount,
    String branch) {}
```

- [ ] **Step 4: Create `SourceLine.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record SourceLine(int line, List<String> calls, String branch) {}
```

- [ ] **Step 5: Update `StmtAnalyzer.java`**

Change `buildStmtDetails` return type and implementation:

```java
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;

List<StmtDetail> buildStmtDetails(List<Stmt> stmts) {
    return stmts.stream()
        .map(stmt -> {
            int line = stmtLine(stmt);
            String jimple = stmt.toString();
            String callTarget = null;
            int callArgCount = 0;
            String branch = null;
            Optional<AbstractInvokeExpr> invoke = extractInvoke(stmt);
            if (invoke.isPresent()) {
                var sig = invoke.get().getMethodSignature();
                callTarget = sig.getDeclClassType().getFullyQualifiedName() + "." + sig.getName();
                callArgCount = invoke.get().getArgCount();
            }
            if (stmt instanceof JIfStmt) {
                branch = ((JIfStmt) stmt).getCondition().toString();
            } else if (stmt instanceof JSwitchStmt) {
                branch = "switch";
            }
            return new StmtDetail(line, jimple, callTarget, callArgCount, branch);
        })
        .collect(Collectors.toList());
}
```

Change `deduplicateToSourceLines` to take and return typed records:

```java
List<SourceLine> deduplicateToSourceLines(List<StmtDetail> stmtDetails) {
    return stmtDetails.stream().collect(ArrayList::new, this::foldDetail, List::addAll);
}

private void foldDetail(List<SourceLine> acc, StmtDetail detail) {
    if (!acc.isEmpty() && acc.get(acc.size() - 1).line() == detail.line()) {
        SourceLine last = acc.remove(acc.size() - 1);
        acc.add(mergeDetail(last, detail));
    } else {
        acc.add(toEntry(detail));
    }
}

private SourceLine toEntry(StmtDetail detail) {
    List<String> calls = detail.callTarget() != null ? new ArrayList<>(List.of(detail.callTarget())) : null;
    return new SourceLine(detail.line(), calls, detail.branch());
}

private SourceLine mergeDetail(SourceLine existing, StmtDetail detail) {
    List<String> calls = existing.calls() != null ? new ArrayList<>(existing.calls()) : new ArrayList<>();
    if (detail.callTarget() != null) calls.add(detail.callTarget());
    String branch = detail.branch() != null ? detail.branch() : existing.branch();
    return new SourceLine(existing.line(), calls.isEmpty() ? null : calls, branch);
}
```

Update `findCallSiteLine` to use `SourceLine` accessors (it takes `CallFrame` whose `sourceTrace` will be updated in Task 2 — for now the method still compiles because `CallFrame.sourceTrace()` returns `List<Map<String, Object>>`; update this in Task 2):

```java
// No change to findCallSiteLine yet — updated in Task 2
```

Remove the now-unused `KEY_*` constants **only after Task 2 confirms nothing references them**. Leave them in place for now.

- [ ] **Step 6: Run tests**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=StmtAnalyzerTest -q 2>&1 | tail -5
```

Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/StmtDetail.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SourceLine.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/StmtAnalyzerTest.java
git commit -m "feat(output): StmtDetail + SourceLine records; type StmtAnalyzer output"
```

---

## Task 2: Update `CallFrame`, `FrameBuilder`, `IntraproceduralSlicer`; add `IntraTrace`; update `BytecodeTracer.trace`

**Files:**
- Modify: `CallFrame.java`
- Modify: `FrameBuilder.java`
- Modify: `StmtAnalyzer.java` (update `findCallSiteLine`)
- Create: `output/TracePath.java`
- Create: `output/MethodTrace.java`
- Create: `output/IntraTrace.java`
- Modify: `IntraproceduralSlicer.java`
- Modify: `BytecodeTracer.java` (trace method)
- Test: `IntraproceduralSlicerTest.java` (or nearest integration test)

- [ ] **Step 1: Write failing tests**

In the test for `IntraproceduralSlicer` (check `BytecodeTracerTest` for the `trace` call):

```java
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.MethodTrace;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import org.mojo.tools.bytecode.output.TracePath;

@Test
void trace_returns_typed_IntraTrace() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    IntraTrace result = tracer.trace("com.example.app.OrderService", 1, 30);
    assertEquals("com.example.app.OrderService", result.className());
    assertFalse(result.traces().isEmpty());
    MethodTrace mt = result.traces().get(0);
    assertNotNull(mt.method());
    assertNotNull(mt.methodSignature());
    assertFalse(mt.paths().isEmpty());
    TracePath path = mt.paths().get(0);
    assertTrue(path.stmtCount() > 0);
    assertFalse(path.sourceTrace().isEmpty());
    assertFalse(path.stmtDetails().isEmpty());
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=BytecodeTracerTest -q 2>&1 | tail -5
```

Expected: compile error.

- [ ] **Step 3: Create `TracePath.java`**

```java
package org.mojo.tools.bytecode.output;

import java.util.List;

public record TracePath(
    int stmtCount,
    int sourceLineCount,
    List<SourceLine> sourceTrace,
    List<StmtDetail> stmtDetails) {}
```

- [ ] **Step 4: Create `MethodTrace.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;

public record MethodTrace(
    String method,
    String methodSignature,
    List<TracePath> paths) {}
```

- [ ] **Step 5: Create `IntraTrace.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;

public record IntraTrace(
    @JsonProperty("class") String className,
    int fromLine,
    int toLine,
    List<MethodTrace> traces) {}
```

- [ ] **Step 6: Update `CallFrame.java`**

```java
package org.mojo.tools.bytecode;

import java.util.List;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;

record CallFrame(
    String className,
    String methodName,
    String methodSignature,
    int entryLine,
    int exitLine,
    List<SourceLine> sourceTrace,
    List<StmtDetail> stmtDetails) {}
```

- [ ] **Step 7: Update `StmtAnalyzer.findCallSiteLine`**

The method accesses `caller.sourceTrace()` — now `List<SourceLine>`:

```java
int findCallSiteLine(CallFrame caller, CallFrame callee) {
    String calleeTarget = callee.className() + "." + callee.methodName();
    int line = caller.sourceTrace().stream()
        .filter(entry -> entry.calls() != null)
        .flatMapToInt(entry -> {
            if (entry.calls().stream().anyMatch(call -> call.equals(calleeTarget))) {
                return IntStream.of(entry.line());
            }
            return IntStream.empty();
        })
        .findFirst()
        .orElse(-1);
    if (line != -1) return line;
    return caller.sourceTrace().stream()
        .filter(entry -> entry.calls() != null)
        .flatMapToInt(entry -> {
            if (entry.calls().stream().anyMatch(call -> call.endsWith("." + callee.methodName()))) {
                return IntStream.of(entry.line());
            }
            return IntStream.empty();
        })
        .findFirst()
        .orElse(-1);
}
```

Remove now-unused `KEY_*` constants from `StmtAnalyzer` **if** nothing else references them (grep first):

```bash
grep -r "StmtAnalyzer\.KEY_" java/bytecode-analysis/src --include="*.java" | grep -v "test\|Test"
```

If only `FrameBuilder` remains (which is about to be updated), remove constants after updating `FrameBuilder`.

- [ ] **Step 8: Update `FrameBuilder.java`**

```java
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;

CallFrame buildFrame(SootMethod method, String sig) {
    String methodClass = method.getDeclaringClassType().getFullyQualifiedName();
    Body body = method.getBody();
    List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getNodes());
    List<StmtDetail> details = stmtAnalyzer.buildStmtDetails(stmts);
    List<SourceLine> srcTrace = stmtAnalyzer.deduplicateToSourceLines(details);
    int minL = stmtAnalyzer.minLine(stmts);
    int maxL = stmtAnalyzer.maxLine(stmts);
    return new CallFrame(methodClass, method.getName(), sig, minL, maxL, srcTrace, details);
}

CallFrame buildFlatFrame(SootMethod method, String sig) {
    String methodClass = method.getDeclaringClassType().getFullyQualifiedName();
    Body body = method.getBody();
    List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getNodes());
    int minL = stmtAnalyzer.minLine(stmts);
    int maxL = stmtAnalyzer.maxLine(stmts);
    List<SourceLine> callTrace = stmts.stream()
        .flatMap(stmt -> {
            int line = stmtAnalyzer.stmtLine(stmt);
            if (line <= 0) return Stream.empty();
            return stmtAnalyzer.extractInvoke(stmt).stream()
                .map(invoke -> {
                    MethodSignature callSig = invoke.getMethodSignature();
                    String callTarget = callSig.getDeclClassType().getFullyQualifiedName()
                        + "." + callSig.getName();
                    return new SourceLine(line, List.of(callTarget), null);
                });
        })
        .collect(Collectors.toList());
    return new CallFrame(methodClass, method.getName(), sig, minL, maxL, callTrace, List.of());
}
```

Remove the `import java.util.LinkedHashMap` and `import java.util.Map` from FrameBuilder if no longer used.

- [ ] **Step 9: Update `IntraproceduralSlicer.java`**

Change `trace` and helper methods:

```java
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.MethodTrace;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import org.mojo.tools.bytecode.output.TracePath;

IntraTrace trace(String className, int fromLine, int toLine) {
    ClassType classType = view.getIdentifierFactory().getClassType(className);
    JavaSootClass clazz = view.getClass(classType)
        .orElseThrow(() -> new RuntimeException("Class not found: " + className));
    List<SootMethod> candidateMethods = resolver.findMethodsContainingLine(clazz, toLine);
    if (candidateMethods.isEmpty()) {
        candidateMethods = resolver.findMethodsContainingLine(clazz, fromLine);
    }
    if (candidateMethods.isEmpty()) {
        throw new RuntimeException("No method found containing line " + toLine + " or " + fromLine + " in " + className);
    }
    List<MethodTrace> traces = candidateMethods.stream()
        .flatMap(method -> buildMethodTrace(method, fromLine, toLine).stream())
        .collect(Collectors.toList());
    return new IntraTrace(className, fromLine, toLine, traces);
}

private Optional<MethodTrace> buildMethodTrace(SootMethod method, int fromLine, int toLine) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    Set<Stmt> fromStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, fromLine));
    Set<Stmt> toStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, toLine));
    if (toStmts.isEmpty()) return Optional.empty();
    List<List<Stmt>> paths = backtrack(graph, fromStmts, toStmts);
    if (paths.isEmpty() && !fromStmts.isEmpty()) return Optional.empty();
    List<TracePath> pathList = paths.stream().map(this::buildTracePath).collect(Collectors.toList());
    return Optional.of(new MethodTrace(method.getName(), method.getSignature().toString(), pathList));
}

private TracePath buildTracePath(List<Stmt> pathStmts) {
    List<StmtDetail> stmtDetails = stmtAnalyzer.buildStmtDetails(pathStmts);
    List<SourceLine> sourceTrace = stmtAnalyzer.deduplicateToSourceLines(stmtDetails);
    return new TracePath(pathStmts.size(), sourceTrace.size(), sourceTrace, stmtDetails);
}
```

- [ ] **Step 10: Update `BytecodeTracer.trace` return type**

In `BytecodeTracer.java`, find the `trace` method and update its return type:

```java
import org.mojo.tools.bytecode.output.IntraTrace;

public IntraTrace trace(String className, int fromLine, int toLine) {
    return slicer.trace(className, fromLine, toLine);
}
```

- [ ] **Step 11: Run full test suite**

```bash
cd java && mvn test -pl bytecode-analysis -q 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 12: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/TracePath.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/MethodTrace.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/IntraTrace.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallFrame.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/FrameBuilder.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/IntraproceduralSlicer.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BytecodeTracer.java
git commit -m "feat(output): IntraTrace/MethodTrace/TracePath records; type CallFrame and IntraproceduralSlicer"
```

---

## Task 3: `LineMapOutput` record; update `LineMapReporter`, `BytecodeTracer.dumpLineMap`, `DumpCommand`

**Files:**
- Create: `output/LineMapOutput.java`
- Modify: `LineMapReporter.java`
- Modify: `BytecodeTracer.java` (dumpLineMap)
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DumpCommand.java`
- Test: `LineMapReporterTest.java`

- [ ] **Step 1: Write failing test**

```java
import org.mojo.tools.bytecode.output.LineMapOutput;
import org.mojo.tools.bytecode.output.MethodLineMap;

@Test
void dumpLineMap_returns_typed_LineMapOutput() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    LineMapOutput result = tracer.dumpLineMap("com.example.app.OrderService");
    assertEquals("com.example.app.OrderService", result.className());
    assertTrue(result.methodCount() > 0);
    assertEquals(result.methodCount(), result.methods().size());
    assertFalse(result.methods().isEmpty());
    MethodLineMap first = result.methods().get(0);
    assertNotNull(first.method());
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=LineMapReporterTest -q 2>&1 | tail -5
```

- [ ] **Step 3: Create `LineMapOutput.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;

public record LineMapOutput(
    @JsonProperty("class") String className,
    int methodCount,
    List<MethodLineMap> methods) {}
```

- [ ] **Step 4: Update `LineMapReporter.dumpLineMap`**

```java
import org.mojo.tools.bytecode.output.LineMapOutput;

LineMapOutput dumpLineMap(String className) {
    ClassType classType = view.getIdentifierFactory().getClassType(className);
    JavaSootClass clazz = view.getClass(classType)
        .orElseThrow(() -> new RuntimeException("Class not found: " + className));
    List<MethodLineMap> methods = clazz.getMethods().stream()
        .filter(SootMethod::hasBody)
        .map(this::buildMethodLineMap)
        .toList();
    return new LineMapOutput(className, methods.size(), methods);
}
```

Remove the `import java.util.LinkedHashMap` and `import java.util.Map` if no longer used.

- [ ] **Step 5: Update `BytecodeTracer.dumpLineMap`**

```java
import org.mojo.tools.bytecode.output.LineMapOutput;

public LineMapOutput dumpLineMap(String className) {
    return lineMapReporter.dumpLineMap(className);
}
```

- [ ] **Step 6: Update `DumpCommand.java`**

```java
import org.mojo.tools.bytecode.output.LineMapOutput;

// In run():
LineMapOutput result = tracer.dumpLineMap(className);
writeJson(output, result);  // or writeStdout(result)
```

Remove the old `Map<String, Object> result` local variable.

- [ ] **Step 7: Run tests**

```bash
cd java && mvn test -pl bytecode-analysis,bytecode-cli -q 2>&1 | tail -5
```

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/LineMapOutput.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/LineMapReporter.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/BytecodeTracer.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DumpCommand.java
git commit -m "feat(output): LineMapOutput record; type LineMapReporter and DumpCommand"
```

---

## Task 4: `DdgInterCfgArtifactBuilder` accepts `CallTree`; `InterProcEdgeBuilder` uses `List<CallTreeEdge>`; `DdgInterCfgCommand` deserializes to `CallTree`

**Files:**
- Modify: `DdgInterCfgArtifactBuilder.java`
- Modify: `InterProcEdgeBuilder.java`
- Modify: `java/bytecode-cli/.../DdgInterCfgCommand.java`
- Test: `DdgInterCfgArtifactBuilderTest.java` and `InterProcEdgeBuilderTest.java`

- [ ] **Step 1: Write failing tests**

In `DdgInterCfgArtifactBuilderTest.java`:

```java
import org.mojo.tools.bytecode.output.CallTree;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;
// ...

@Test
void build_accepts_CallTree() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    CallTree callTree = new ForwardCallTreeBuilder(tracer)
        .build("com.example.app.OrderService", "processOrder", List.of(), 0);
    Artifact artifact = new DdgInterCfgArtifactBuilder(tracer).build(callTree);
    assertNotNull(artifact);
    assertFalse(artifact.ddg().nodes().isEmpty());
}
```

In `InterProcEdgeBuilderTest.java`:

```java
@Test
void build_accepts_CallTreeEdge_list() {
    List<CallTreeEdge> calls = List.of(
        new CallTreeEdge("<A: void a()>", "<B: void b()>", 0, Map.of(), null));
    var builder = new InterProcEdgeBuilder();
    List<DdgEdge> edges = builder.build(List.of(), List.of(), calls);
    assertNotNull(edges);
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest="DdgInterCfgArtifactBuilderTest,InterProcEdgeBuilderTest" -q 2>&1 | tail -5
```

- [ ] **Step 3: Update `InterProcEdgeBuilder.java`**

Change all three public methods to take `List<CallTreeEdge>` instead of `List<Map<String, Object>>`:

```java
import org.mojo.tools.bytecode.output.CallTreeEdge;

public List<DdgEdge> build(
    List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    List<DdgEdge> result = new ArrayList<>();
    result.addAll(buildParamEdges(nodes, localEdges, calls));
    result.addAll(buildReturnEdges(nodes, calls));
    return result;
}

public List<DdgEdge> buildReturnEdges(List<DdgNode> nodes, List<CallTreeEdge> calls) {
    return calls.stream()
        .flatMap(call -> {
            String caller = call.fromSig();
            String callee = call.to();
            // ... rest unchanged
        })
        .toList();
}

public List<DdgEdge> buildParamEdges(
    List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    // ...
    for (CallTreeEdge call : calls) {
        String callerSig = call.fromSig();
        String calleeSig = call.to();
        // ... rest unchanged
    }
    return edges;
}
```

- [ ] **Step 4: Update `DdgInterCfgArtifactBuilder.java`**

Change `build` signature and remove all raw casts:

```java
import org.mojo.tools.bytecode.output.CallTree;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;

public Artifact build(CallTree input) {
    Map<String, CallTreeNode> nodes = input.nodes();
    if (nodes == null || nodes.isEmpty()) throw new IllegalArgumentException("'nodes' must not be empty");

    Map<String, Object> inputMetadata = input.metadata();
    String root = (String) inputMetadata.getOrDefault("root", "");
    String inputTool = (String) inputMetadata.getOrDefault("tool", "");

    Map<String, String> metadata = new java.util.LinkedHashMap<>();
    metadata.put("root", root);
    metadata.put("tool", "ddg-inter-cfg");
    if (!inputTool.isEmpty()) metadata.put("inputTool", inputTool);

    List<CallTreeEdge> calls = input.calls();

    List<CalltreeNode> calltreeNodes = new ArrayList<>();
    for (Map.Entry<String, CallTreeNode> entry : nodes.entrySet()) {
        String sig = entry.getKey();
        CallTreeNode nodeInfo = entry.getValue();
        ReflectiveTypeResolver.MethodTypes methodTypes = typeResolver != null
            ? typeResolver.resolveMethod(nodeInfo.className(), nodeInfo.method(),
                SootSignatureParser.erasedParamTypes(sig))
            : null;
        calltreeNodes.add(new CalltreeNode(sig, nodeInfo.className(), nodeInfo.method(),
            methodTypes != null ? methodTypes.returnType() : null,
            methodTypes != null ? methodTypes.paramTypes() : List.of()));
    }
    List<CalltreeEdge> calltreeEdges = calls.stream()
        .map(c -> new CalltreeEdge(c.fromSig(), c.to()))
        .toList();
    CalltreeGraph calltree = new CalltreeGraph(calltreeNodes, calltreeEdges);

    List<DdgNode> ddgNodes = new ArrayList<>();
    List<DdgEdge> ddgEdges = new ArrayList<>();
    DdgInterCfgMethodGraphBuilder methodBuilder = new DdgInterCfgMethodGraphBuilder(tracer.getStmtAnalyzer());
    for (String sig : nodes.keySet()) {
        SootMethod method = tracer.resolveMethod(sig);
        if (!method.hasBody()) continue;
        DdgInterCfgMethodGraphBuilder.MethodDdgPayload payload = methodBuilder.build(method, sig);
        ddgNodes.addAll(payload.nodes());
        ddgEdges.addAll(payload.edges());
    }

    InterProcEdgeBuilder interProcBuilder = new InterProcEdgeBuilder();
    ddgEdges.addAll(interProcBuilder.build(ddgNodes, ddgEdges, calls));

    Set<String> inScopeMethodSigs = new HashSet<>(nodes.keySet());
    DdgGraph rawDdg = new DdgGraph(ddgNodes, ddgEdges);
    DdgGraph enrichedDdg = enricher != null ? enricher.enrich(rawDdg, inScopeMethodSigs) : rawDdg;
    return new Artifact(metadata, calltree, enrichedDdg, Map.of());
}
```

- [ ] **Step 5: Update `DdgInterCfgCommand.java`**

```java
import org.mojo.tools.bytecode.output.CallTree;

// In run():
CallTree inputGraph = readInputGraph();
// ...
Artifact artifact = new DdgInterCfgArtifactBuilder(tracer, enricher, typeResolver).build(inputGraph);

// buildEnricher signature:
private FieldDepEnricher buildEnricher(BytecodeTracer tracer, CallTree input) { ... }

// readInputGraph:
private CallTree readInputGraph() throws IOException {
    if (input != null) {
        return mapper.readValue(input.toFile(), CallTree.class);
    }
    return mapper.readValue(System.in, CallTree.class);
}
```

Note: `mapper.readValue(file, CallTree.class)` works because `CallTree` is a concrete record with typed fields, and `CallTreeNode`/`CallTreeEdge` use `@JsonNaming`+`@JsonProperty` annotations that Jackson honours during deserialization. If the input JSON contains unknown fields (e.g. from older calltrees), ensure `BaseCommand.mapper` has `FAIL_ON_UNKNOWN_PROPERTIES` disabled (check `BaseCommand` — add `mapper.configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false)` if not already set).

- [ ] **Step 6: Run full test suite**

```bash
cd java && mvn test -q 2>&1 | tail -10
```

- [ ] **Step 7: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgInterCfgArtifactBuilder.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DdgInterCfgCommand.java
git commit -m "feat(output): DdgInterCfgArtifactBuilder accepts CallTree; InterProcEdgeBuilder uses CallTreeEdge"
```

---

## Task 5: `DdgSlice` records; update `DdgSliceBuilder`, `DdgSliceCommand`

**Files:**
- Create: `output/SliceSeed.java`
- Create: `output/SliceEndpoint.java`
- Create: `output/SliceEdgeInfo.java`
- Create: `output/SliceEdge.java`
- Create: `output/SliceNode.java`
- Create: `output/DdgSlice.java`
- Modify: `DdgSliceBuilder.java`
- Modify: `java/bytecode-cli/.../DdgSliceCommand.java`
- Test: `DdgSliceBuilderTest.java`

- [ ] **Step 1: Write failing tests**

```java
import org.mojo.tools.bytecode.output.DdgSlice;
import org.mojo.tools.bytecode.output.SliceNode;
import org.mojo.tools.bytecode.output.SliceEdge;

@Test
void build_returns_typed_DdgSlice() {
    // build artifact first (use DdgInterCfgArtifactBuilder)
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    CallTree callTree = new ForwardCallTreeBuilder(tracer)
        .build("com.example.app.OrderService", "processOrder", List.of(), 0);
    Artifact artifact = new DdgInterCfgArtifactBuilder(tracer).build(callTree);
    String sig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
    DdgSlice result = new DdgSliceBuilder().build(artifact, sig, "order");
    assertNotNull(result.seed());
    assertEquals(sig, result.seed().method());
    assertEquals("order", result.seed().localVar());
    assertNotNull(result.nodes());
    assertNotNull(result.edges());
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=DdgSliceBuilderTest -q 2>&1 | tail -5
```

- [ ] **Step 3: Create the six slice records**

`SliceSeed.java`:
```java
package org.mojo.tools.bytecode.output;
import com.fasterxml.jackson.annotation.JsonProperty;
public record SliceSeed(String method, @JsonProperty("local_var") String localVar) {}
```

`SliceEndpoint.java`:
```java
package org.mojo.tools.bytecode.output;
public record SliceEndpoint(String method, String stmtId) {}
```

`SliceEdgeInfo.java`:
```java
package org.mojo.tools.bytecode.output;
import com.fasterxml.jackson.annotation.JsonInclude;
@JsonInclude(JsonInclude.Include.NON_NULL)
public record SliceEdgeInfo(String kind, String field) {}
```

`SliceEdge.java`:
```java
package org.mojo.tools.bytecode.output;
import com.fasterxml.jackson.annotation.JsonProperty;
public record SliceEdge(
    SliceEndpoint from, SliceEndpoint to,
    @JsonProperty("edge_info") SliceEdgeInfo edgeInfo) {}
```

`SliceNode.java`:
```java
package org.mojo.tools.bytecode.output;
import com.fasterxml.jackson.annotation.JsonProperty;
public record SliceNode(
    String method, String stmtId, String stmt,
    @JsonProperty("local_var") String localVar,
    int line, String kind) {}
```

`DdgSlice.java`:
```java
package org.mojo.tools.bytecode.output;
import java.util.List;
public record DdgSlice(SliceSeed seed, List<SliceNode> nodes, List<SliceEdge> edges) {}
```

- [ ] **Step 4: Update `DdgSliceBuilder.java`**

```java
import org.mojo.tools.bytecode.output.*;

public DdgSlice build(Artifact artifact, String methodSig, String localVar) {
    Map<String, DdgNode> nodeIndex = buildNodeIndex(artifact.ddg().nodes());
    List<SliceNode> resultNodes = new ArrayList<>();
    List<SliceEdge> resultEdges = new ArrayList<>();
    // ... (worklist loop unchanged, just change buildResultNode and buildEdge calls)
    return new DdgSlice(new SliceSeed(methodSig, localVar), resultNodes, resultEdges);
}

private SliceNode buildResultNode(DdgNode node, String localVar) {
    return new SliceNode(node.method(), node.stmtId(), node.stmt(), localVar, node.line(), node.kind().name());
}

private SliceEdge buildEdge(String fromId, String fromMethod, String toId, String toMethod, EdgeInfo edgeInfo) {
    String kind = edgeInfo.kindName();
    String field = edgeInfo instanceof HeapEdge he ? he.field() : null;
    return new SliceEdge(
        new SliceEndpoint(fromMethod, extractLocalId(fromId)),
        new SliceEndpoint(toMethod, extractLocalId(toId)),
        new SliceEdgeInfo(kind, field));
}
```

- [ ] **Step 5: Update `DdgSliceCommand.java`**

```java
import org.mojo.tools.bytecode.output.DdgSlice;

// In run():
DdgSlice result = new DdgSliceBuilder().build(artifact, method, localVar);
writeJson(output, result);  // or writeStdout(result)
```

- [ ] **Step 6: Run tests**

```bash
cd java && mvn test -q 2>&1 | tail -10
```

- [ ] **Step 7: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SliceSeed.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SliceEndpoint.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SliceEdgeInfo.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SliceEdge.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/SliceNode.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/DdgSlice.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgSliceBuilder.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DdgSliceCommand.java
git commit -m "feat(output): DdgSlice records; type DdgSliceBuilder output"
```

---

## Task 6: `CfgChild` + `MethodCfg` records; update `ForwardTracer`

**Files:**
- Create: `output/CfgChild.java`
- Create: `output/MethodCfg.java`
- Modify: `ForwardTracer.java`
- Test: `ForwardTracerTest.java`

**Note:** `MethodCfg.blocks` and `MethodCfg.edges` stay as `List<Map<String, Object>>` because they contain a mix of real CFG blocks/edges and virtual "drilldown" entries. Only `children`, `sourceTrace`, and `traps` become fully typed.

- [ ] **Step 1: Write failing tests**

In `ForwardTracerTest.java`:

```java
import org.mojo.tools.bytecode.output.CfgChild;
import org.mojo.tools.bytecode.output.MethodCfg;

@Test
void buildMethodCFG_returns_MethodCfg() {
    // This is tested indirectly via writeCfgIndex or the trace path.
    // Add a test that invokes the pipeline and checks typed accessors.
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var forwardTracer = new ForwardTracer(tracer);
    // Build via ForwardCallTreeBuilder which calls buildMethodCFG internally
    // Instead test buildChildNode directly (package-private):
    var ft = new ForwardTracer(); // no-arg constructor for unit tests
    CfgChild child = ft.buildChildNode(
        "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        Classification.NORMAL, 10);
    assertEquals("com.example.app.OrderService", child.className());
    assertEquals("processOrder", child.method());
    assertEquals(10, child.callSiteLine());
    assertEquals(Boolean.TRUE, child.ref());
    assertNull(child.cycle());
    assertNull(child.filtered());
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=ForwardTracerTest -q 2>&1 | tail -5
```

- [ ] **Step 3: Create `CfgChild.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record CfgChild(
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    Integer callSiteLine,
    Boolean ref,
    Boolean cycle,
    Boolean filtered) {}
```

- [ ] **Step 4: Create `MethodCfg.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;
import java.util.Map;

public record MethodCfg(
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    int lineStart,
    int lineEnd,
    int sourceLineCount,
    List<SourceLine> sourceTrace,
    List<Map<String, Object>> blocks,
    List<Map<String, Object>> edges,
    List<TrapHandler> traps,
    List<CfgChild> children) {}
```

- [ ] **Step 5: Update `ForwardTracer.buildChildNode`**

```java
import org.mojo.tools.bytecode.output.CfgChild;

CfgChild buildChildNode(String calleeSig, Classification classification, int callSiteLine) {
    String className = extractClassName(calleeSig);
    String method = extractMethodName(calleeSig);
    Integer csLine = callSiteLine > 0 ? callSiteLine : null;
    Boolean ref = classification == Classification.NORMAL ? Boolean.TRUE : null;
    Boolean cycle = classification == Classification.CYCLE ? Boolean.TRUE : null;
    Boolean filtered = classification == Classification.FILTERED ? Boolean.TRUE : null;
    return new CfgChild(className, method, calleeSig, csLine, ref, cycle, filtered);
}
```

- [ ] **Step 6: Update `ForwardTracer.buildMethodCFG`**

Change return type to `MethodCfg` and update `children` list building:

```java
import org.mojo.tools.bytecode.output.CfgChild;
import org.mojo.tools.bytecode.output.MethodCfg;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.TrapHandler;

private MethodCfg buildMethodCFG(String sig, Map<String, SootMethod> sigToMethod, DiscoveryResult discovery) {
    SootMethod method = sigToMethod.get(sig);
    CallFrame frame = tracer.buildFrame(method, sig);

    BlockTrace blockInfo = buildBlockTrace(method);
    List<Map<String, Object>> blocks = new ArrayList<>();
    for (CfgBlock block : blockInfo.blocks()) {
        Map<String, Object> blockMap = new LinkedHashMap<>();
        blockMap.put("id", block.id());
        List<Map<String, Object>> stmts = new ArrayList<>();
        for (CfgBlockStmt stmt : block.stmts()) {
            Map<String, Object> s = new LinkedHashMap<>();
            s.put("stmtId", stmt.stmtId());
            s.put("line", stmt.line());
            stmts.add(s);
        }
        blockMap.put("stmts", stmts);
        blocks.add(blockMap);
    }
    List<Map<String, Object>> edges = new ArrayList<>();
    for (CfgEdge edge : blockInfo.edges()) {
        Map<String, Object> edgeMap = new LinkedHashMap<>();
        edgeMap.put("fromBlock", edge.fromBlock());
        edgeMap.put("toBlock", edge.toBlock());
        if (edge.label() != null) edgeMap.put("label", edge.label());
        if (edge.kind() != null) edgeMap.put(F_KIND, edge.kind());
        if (edge.trapType() != null) edgeMap.put("trapType", edge.trapType());
        edges.add(edgeMap);
    }

    List<CfgChild> children = new ArrayList<>();
    List<DiscoveryResult.CalleeEntry> callees = discovery.calleeMap().getOrDefault(sig, List.of());
    for (int i = 0; i < callees.size(); i++) {
        DiscoveryResult.CalleeEntry entry = callees.get(i);
        int csLine = resolveCallSiteLine(frame, entry.signature());
        children.add(buildChildNode(entry.signature(), entry.classification(), csLine));

        String refBlockId = "R" + i;
        Map<String, Object> refBlock = new LinkedHashMap<>();
        refBlock.put("id", refBlockId);
        refBlock.put(F_METHOD_SIGNATURE, entry.signature());
        refBlock.put(F_CLASS, extractClassName(entry.signature()));
        refBlock.put(F_METHOD, extractMethodName(entry.signature()));
        refBlock.put(F_KIND, "drilldown");
        refBlock.put("stmts", List.of());
        blocks.add(refBlock);

        String srcBlock = findBlockForLine(blocks, csLine);
        Map<String, Object> drilldown = new LinkedHashMap<>();
        drilldown.put("fromBlock", srcBlock.isEmpty() ? firstBlockId(blocks) : srcBlock);
        drilldown.put("toBlock", refBlockId);
        drilldown.put(F_KIND, "drilldown");
        edges.add(drilldown);
    }

    int lineStart = frame.entryLine();
    int lineEnd = frame.exitLine();
    return new MethodCfg(
        frame.className(), frame.methodName(), sig,
        lineStart, lineEnd, lineEnd - lineStart + 1,
        frame.sourceTrace(),
        blocks, edges,
        blockInfo.traps(),
        children);
}
```

- [ ] **Step 7: Update `writeCfgIndex` to use `Future<MethodCfg>`**

```java
List<Map.Entry<String, Future<MethodCfg>>> futures = new ArrayList<>(total);
for (String sig : sigToMethod.keySet()) {
    futures.add(Map.entry(sig, pool.submit(() -> buildMethodCFG(sig, sigToMethod, discovery))));
}
// ...
for (Map.Entry<String, Future<MethodCfg>> entry : futures) {
    // ...
    gen.writeObjectField(entry.getKey(), entry.getValue().get());
}
```

- [ ] **Step 8: Run tests**

```bash
cd java && mvn test -q 2>&1 | tail -10
```

- [ ] **Step 9: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CfgChild.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/MethodCfg.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java
git commit -m "feat(output): CfgChild + MethodCfg records; type ForwardTracer.buildMethodCFG"
```

---

## Task 7: Remove `CallTreeEdge.edgeInfo` (always `Map.of()`)

**Files:**
- Modify: `output/CallTreeEdge.java`
- Modify: `ForwardCallTreeBuilder.java`
- Modify: `ReverseCallTreeBuilder.java`
- Modify: `BidirectionalCallTreeBuilder.java` (in merge loop)
- Test: `OutputRecordSerializationTest.java` (update)

`edgeInfo` is constructed as `Map.of()` everywhere and never read by any consumer. Removing it simplifies the record and eliminates the last `Map<String, Object>` field in the output package.

- [ ] **Step 1: Write failing test**

In `OutputRecordSerializationTest.java`:

```java
@Test
void callTreeEdge_has_no_edgeInfo_field() throws Exception {
    CallTreeEdge edge = new CallTreeEdge("<A: void a()>", "<B: void b()>", 5, null);
    String json = mapper.writeValueAsString(edge);
    assertFalse(json.contains("edge_info"), "edgeInfo must be removed from CallTreeEdge");
    assertTrue(json.contains("\"from\""));
    assertTrue(json.contains("\"to\""));
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-analysis -Dtest=OutputRecordSerializationTest -q 2>&1 | tail -5
```

Expected: compile error (`CallTreeEdge` constructor has 5 args, test uses 4).

- [ ] **Step 3: Update `CallTreeEdge.java`**

```java
package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CallTreeEdge(
    @JsonProperty("from") String fromSig,
    String to,
    int callSiteLine,
    Boolean cycle) {}
```

- [ ] **Step 4: Update `ForwardCallTreeBuilder.buildCall`**

```java
private CallTreeEdge buildCall(String from, String to, int callSiteLine, boolean cycle) {
    return new CallTreeEdge(from, to, callSiteLine, cycle ? Boolean.TRUE : null);
}
```

- [ ] **Step 5: Update `ReverseCallTreeBuilder.buildCall`**

```java
private CallTreeEdge buildCall(String from, String to) {
    return new CallTreeEdge(from, to, 0, null);
}
```

- [ ] **Step 6: Update `BidirectionalCallTreeBuilder`**

The merge loop uses `call.fromSig()` and `call.to()` — no change needed there. Check for any remaining `edgeInfo` references:

```bash
grep -r "edgeInfo\|edge_info" java/bytecode-analysis/src --include="*.java" | grep -v test
```

Should return nothing (or only the removed line). Remove any remaining references.

- [ ] **Step 7: If `DdgInterCfgCommand.readInputGraph` is now deserializing `CallTree` from files that still contain `"edge_info": {}`, ensure unknown properties are ignored**

In `BaseCommand.java`, verify (or add):

```java
mapper.configure(com.fasterxml.jackson.databind.DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);
```

- [ ] **Step 8: Run full test suite**

```bash
cd java && mvn test -q 2>&1 | tail -10
```

- [ ] **Step 9: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/CallTreeEdge.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardCallTreeBuilder.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ReverseCallTreeBuilder.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BaseCommand.java
git commit -m "feat(output): remove edgeInfo from CallTreeEdge (always empty)"
```

---

## Task 8: `SymbolTypesCommand` typed output records

**Files:**
- Create: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/SymbolEntry.java`
- Create: `.../output/ResolvedCall.java`
- Create: `.../output/CallEntry.java`
- Create: `.../output/MethodEntry.java`
- Create: `.../output/ClassSymbols.java`
- Modify: `SymbolTypesCommand.java`
- Test: `SymbolTypesCommandTest.java`

- [ ] **Step 1: Write failing test**

```java
import org.mojo.tools.bytecode.cli.output.ClassSymbols;
import org.mojo.tools.bytecode.cli.output.MethodEntry;

@Test
void extractMethods_returns_typed_MethodEntry_list() {
    // Run SymbolTypesCommand with a test source file and verify typed output shape
    // (Adapt to existing test setup in SymbolTypesCommandTest)
    ClassSymbols result = /* invoke SymbolTypesCommand programmatically */;
    assertEquals("com.example.app.OrderService", result.className());
    assertFalse(result.methods().isEmpty());
    MethodEntry m = result.methods().get(0);
    assertNotNull(m.method());
    assertNotNull(m.symbols());
    assertNotNull(m.calls());
}
```

- [ ] **Step 2: Run to confirm failure**

```bash
cd java && mvn test -pl bytecode-cli -Dtest=SymbolTypesCommandTest -q 2>&1 | tail -5
```

- [ ] **Step 3: Create the five output records**

`SymbolEntry.java`:
```java
package org.mojo.tools.bytecode.cli.output;
import java.util.List;
public record SymbolEntry(String name, String type, List<Integer> scope) {}
```

`ResolvedCall.java`:
```java
package org.mojo.tools.bytecode.cli.output;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
@JsonInclude(JsonInclude.Include.NON_NULL)
public record ResolvedCall(
    @JsonProperty("declaring_type") String declaringType,
    String signature,
    @JsonProperty("return_type") String returnType) {}
```

`CallEntry.java`:
```java
package org.mojo.tools.bytecode.cli.output;
import com.fasterxml.jackson.annotation.JsonInclude;
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CallEntry(int line, int col, String name, ResolvedCall resolved) {}
```

`MethodEntry.java`:
```java
package org.mojo.tools.bytecode.cli.output;
import java.util.List;
public record MethodEntry(String method, List<SymbolEntry> symbols, List<CallEntry> calls) {}
```

`ClassSymbols.java`:
```java
package org.mojo.tools.bytecode.cli.output;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;
public record ClassSymbols(@JsonProperty("class") String className, List<MethodEntry> methods) {}
```

- [ ] **Step 4: Update `SymbolTypesCommand.java`**

```java
import org.mojo.tools.bytecode.cli.output.*;

// In run():
List<MethodEntry> methods = extractMethods(classDecl, className);
ClassSymbols result = new ClassSymbols(className, methods);
writeJson(output, result);  // or writeStdout(result)

// extractMethods:
private List<MethodEntry> extractMethods(ClassOrInterfaceDeclaration classDecl, String fqcn) {
    List<VariableDeclarator> fieldDecls = classDecl.getFields().stream()
        .flatMap(fd -> fd.getVariables().stream()).toList();
    return classDecl.getMethods().stream()
        .map(method -> methodEntry(method, fqcn, fieldDecls))
        .toList();
}

private MethodEntry methodEntry(MethodDeclaration method, String fqcn, List<VariableDeclarator> fieldDecls) {
    BlockStmt body = method.getBody().orElseThrow();
    Range bodyRange = body.getRange().orElseThrow();
    Stream<SymbolEntry> thisStream = method.isStatic() ? Stream.empty()
        : Stream.of(symbolEntry("this", fqcn, bodyRange));
    Set<String> referencedFields = referencedFieldNames(body, fieldDecls);
    Stream<SymbolEntry> fieldStream = fieldDecls.stream()
        .filter(d -> referencedFields.contains(d.getNameAsString()))
        .map(d -> symbolEntry(d.getNameAsString(), resolveLocalType(d), bodyRange));
    Stream<SymbolEntry> paramStream = method.getParameters().stream()
        .map(p -> symbolEntry(p.getNameAsString(), resolveParamType(p), bodyRange));
    Stream<SymbolEntry> localStream = body.findAll(VariableDeclarator.class).stream()
        .map(d -> symbolEntry(d.getNameAsString(), resolveLocalType(d), localScope(d, body)));
    List<SymbolEntry> symbols = Stream.concat(
            Stream.concat(Stream.concat(thisStream, fieldStream), paramStream), localStream)
        .toList();
    return new MethodEntry(method.getNameAsString(), symbols, collectCalls(method));
}

private List<CallEntry> collectCalls(MethodDeclaration method) {
    return method.findAll(MethodCallExpr.class).stream().map(this::callEntry).toList();
}

private CallEntry callEntry(MethodCallExpr call) {
    Range range = call.getName().getRange().orElseThrow();
    return new CallEntry(range.begin.line, range.begin.column, call.getNameAsString(), resolvedEntry(call));
}

private ResolvedCall resolvedEntry(MethodCallExpr call) {
    try {
        ResolvedMethodDeclaration decl = call.resolve();
        return new ResolvedCall(decl.declaringType().getQualifiedName(),
            decl.getSignature(), decl.getReturnType().describe());
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
        return null;
    }
}

private SymbolEntry symbolEntry(String name, String type, Range range) {
    return new SymbolEntry(name, type,
        List.of(range.begin.line, range.begin.column, range.end.line, range.end.column));
}
```

- [ ] **Step 5: Run full test suite**

```bash
cd java && mvn test -q 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/ \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/SymbolTypesCommand.java
git commit -m "feat(output): ClassSymbols/MethodEntry/SymbolEntry/CallEntry records; type SymbolTypesCommand output"
```

---

## Verification

After all tasks:

```bash
# Confirm Map<String, Object> is gone from production code (only intentional exceptions remain)
grep -rn "Map<String, Object>" java/bytecode-analysis/src/main/java --include="*.java" \
  | grep -v "ValueToMap\|JimpleStmtJsonSerializer\|DdgNode\|metadata\|MethodCfg"
# Expected: empty or only the intentional Map<String, Object> fields in MethodCfg.blocks/edges

# Full test suite
cd java && mvn test -q 2>&1 | tail -5
# Expected: BUILD SUCCESS
```

**Intentional remaining `Map<String, Object>` after this plan:**
- `ValueToMap.convert` — dynamic Jimple AST serializer; shape varies per node type
- `JimpleStmtJsonSerializer.serialize` — same domain
- `DdgNode.leftOp/rightOp/invokeExpr/returnOp` — Jimple AST shapes flowing to JSON
- `CallTree.metadata`, `UsagesBuilder` metadata — legitimately variable per command
- `MethodCfg.blocks`, `MethodCfg.edges` — mixed real CFG + drilldown virtual entries
