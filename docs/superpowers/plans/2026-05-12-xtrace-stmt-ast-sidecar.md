# Xtrace Statement-AST Sidecar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `xtrace` emit two mandatory file outputs in one run: the CFG envelope and a statement-AST sidecar keyed by deterministic global statement IDs, with best-effort source-name recovery metadata.

**Architecture:** Refactor CLI output ownership so `xtrace` can drop inherited `--output` without affecting other commands. Add one canonical per-method statement-indexing helper in Java, reuse it for both CFG stmt ID emission and sidecar generation, and serialize rich Jimple statement metadata into a separate JSON artifact keyed by `<methodSignature>#sN`.

**Tech Stack:** Java 21, picocli, Jackson, SootUp, existing JUnit fixture tests, shell e2e tests in `test-fixtures/tests`

---

## File Structure

**Create:**
- `java/bytecode-analysis/src/main/java/tools/bytecode/StatementIdIndex.java` — canonical per-method statement ordering and deterministic `<methodSig>#sN` lookup
- `java/bytecode-analysis/src/main/java/tools/bytecode/XtraceStmtAstSidecarBuilder.java` — builds the sidecar JSON from traced methods and shared stmt IDs
- `java/bytecode-model/src/main/java/tools/bytecode/artifact/StmtToMap.java` — serializes Jimple `Stmt` objects into structured JSON payloads
- `java/bytecode-model/src/test/java/tools/bytecode/artifact/StmtToMapTest.java` — unit tests for stmt serialization
- `java/bytecode-analysis/src/test/java/tools/bytecode/StatementIdIndexTest.java` — unit tests for deterministic stmt ID assignment
- `java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandOutputFlagsTest.java` — CLI tests for mandatory `--cfg-output` and `--stmt-ast-output`
- `test-fixtures/tests/test_xtrace_stmt_ast_sidecar.sh` — end-to-end validation of both outputs and sidecar joins

**Modify:**
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/BaseCommand.java` — remove inherited `--output`, keep shared JSON helpers only
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/BuildCgCommand.java` — own `--output` locally after `BaseCommand` refactor
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/DumpCommand.java` — own `--output` locally after `BaseCommand` refactor
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java` — own `--output` locally after `BaseCommand` refactor
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgSliceCommand.java` — own `--output` locally after `BaseCommand` refactor
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java` — own `--output` locally after `BaseCommand` refactor
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java` — replace `--output` with mandatory `--cfg-output` and `--stmt-ast-output`
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java` — remove outdated stdout/`--output` wording for `xtrace`
- `java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandMutexTest.java` — adjust parse coverage for new required output flags
- `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java` — emit `stmtId` in CFG statements and return sidecar payload data
- `java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerTest.java` — assert `stmtId` presence and sidecar consistency
- `java/bytecode-model/src/main/java/tools/bytecode/artifact/ValueToMap.java` — extend value serialization if `StmtToMap` needs missing ref/expr support
- `README.md` — update `xtrace` invocation examples and schema docs
- `CHEATSHEET.md` — update `xtrace` command examples and output expectations
- existing `test-fixtures/tests/test_xtrace_*.sh`, `test_fixtures/tests/test_ftrace_inter_slice.sh`, `test-fixtures/tests/test_full_pipeline.sh`, `test-fixtures/tests/test_prolog_runner_e2e.sh` — replace `--output` / pipes with explicit `--cfg-output` where applicable

**Reference:**
- `docs/superpowers/specs/2026-05-12-xtrace-stmt-ast-sidecar-design.md`
- `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java`
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java`
- `java/bytecode-model/src/main/java/tools/bytecode/artifact/ValueToMap.java`

### Task 1: Refactor CLI Output Ownership And Xtrace Flags

**Files:**
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/BaseCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/BuildCgCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/DumpCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgSliceCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java`
- Test: `java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandMutexTest.java`
- Test: `java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandOutputFlagsTest.java`

- [ ] **Step 1: Write the failing CLI tests for the new xtrace contract**

```java
package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import picocli.CommandLine;
import picocli.CommandLine.MissingParameterException;

class XtraceCommandOutputFlagsTest {

  private static final String FAKE_CLASSPATH = "/tmp/fake";

  private void parseArgs(String... args) {
    new CommandLine(new CLI()).parseArgs(args);
  }

  @Test
  void rejectsMissingCfgOutput() {
    assertThrows(
        MissingParameterException.class,
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--stmt-ast-output",
                "/tmp/stmt-ast.json"));
  }

  @Test
  void rejectsMissingStmtAstOutput() {
    assertThrows(
        MissingParameterException.class,
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--cfg-output",
                "/tmp/trace.json"));
  }

  @Test
  void acceptsBothOutputFlags() {
    assertDoesNotThrow(
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--cfg-output",
                "/tmp/trace.json",
                "--stmt-ast-output",
                "/tmp/stmt-ast.json"));
  }
}
```

- [ ] **Step 2: Run the CLI tests to verify they fail**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=XtraceCommandMutexTest,XtraceCommandOutputFlagsTest test
```

Expected:

```text
FAILURE ... XtraceCommandOutputFlagsTest
```

- [ ] **Step 3: Refactor BaseCommand so --output is no longer inherited**

```java
abstract class BaseCommand implements Runnable {

  @ParentCommand CLI parent;

  final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  BytecodeTracer createTracer() {
    return new BytecodeTracer(parent.classpath, parent.prefix, null);
  }

  protected void writeJson(Path output, Object result, String label) throws IOException {
    Files.createDirectories(output.getParent());
    mapper.writeValue(output.toFile(), result);
    System.err.println(label + ": " + output);
  }

  protected void writeStdout(Object result) throws IOException {
    System.out.println(mapper.writeValueAsString(result));
  }
}
```

- [ ] **Step 4: Give non-xtrace commands their own local --output option**

```java
@Option(names = "--output", description = "Write JSON to file instead of stdout")
Path output;

@Override
public void run() {
  Map<String, Object> result = tracer.dumpLineMap(className);
  if (output != null) {
    writeJson(output, result, "Output");
  } else {
    writeStdout(result);
  }
}
```

- [ ] **Step 5: Replace xtrace --output with mandatory --cfg-output and --stmt-ast-output**

```java
@Option(names = "--cfg-output", required = true, description = "Write CFG envelope JSON here")
Path cfgOutput;

@Option(
    names = "--stmt-ast-output",
    required = true,
    description = "Write statement AST sidecar JSON here")
Path stmtAstOutput;
```

- [ ] **Step 6: Update CLI help text so xtrace is no longer described as stdout-first**

```java
"JSON-producing commands write to stdout by default; use --output <file> to write a file.",
"Exception: xtrace requires --cfg-output and --stmt-ast-output and does not emit JSON to stdout.",
```

- [ ] **Step 7: Run the CLI tests to verify they pass**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=XtraceCommandMutexTest,XtraceCommandOutputFlagsTest test
```

Expected:

```text
BUILD SUCCESS
```

- [ ] **Step 8: Commit the CLI refactor**

```bash
git add java/bytecode-cli/src/main/java/tools/bytecode/cli/BaseCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/BuildCgCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/DumpCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgSliceCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/ReachingConditionsCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/CLI.java \
  java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandMutexTest.java \
  java/bytecode-cli/src/test/java/tools/bytecode/cli/XtraceCommandOutputFlagsTest.java
git commit -m "refactor(cli): make xtrace use dual output flags"
```

### Task 2: Add Deterministic Statement ID Assignment

**Files:**
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/StatementIdIndex.java`
- Create: `java/bytecode-analysis/src/test/java/tools/bytecode/StatementIdIndexTest.java`
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java`
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerTest.java`

- [ ] **Step 1: Write the failing unit tests for deterministic stmt IDs**

```java
class StatementIdIndexTest {

  @Test
  void assignsReadableGlobalIds() {
    StatementIdIndex index = StatementIdIndex.create(method);
    assertEquals(
        "<com.example.app.OrderService: java.lang.String processOrder(int)>#s0",
        index.idFor(index.orderedStatements().get(0)));
  }

  @Test
  void repeatedIndexBuildsProduceSameIds() {
    StatementIdIndex first = StatementIdIndex.create(method);
    StatementIdIndex second = StatementIdIndex.create(method);

    assertEquals(
        first.orderedStatements().stream().map(first::idFor).toList(),
        second.orderedStatements().stream().map(second::idFor).toList());
  }
}
```

- [ ] **Step 2: Run the new stmt ID tests to verify they fail**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=StatementIdIndexTest test
```

Expected:

```text
FAILURE ... cannot find symbol StatementIdIndex
```

- [ ] **Step 3: Implement the canonical stmt indexing helper**

```java
package tools.bytecode;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;

final class StatementIdIndex {

  private final String methodSignature;
  private final List<Stmt> orderedStatements;
  private final Map<Stmt, String> stmtToId;

  static StatementIdIndex create(SootMethod method) {
    List<Stmt> ordered = method.getBody().getStmtGraph().getBlocksSorted().stream()
        .flatMap(block -> block.getStmts().stream())
        .toList();

    Map<Stmt, String> ids = new LinkedHashMap<>();
    for (int i = 0; i < ordered.size(); i++) {
      ids.put(ordered.get(i), method.getSignature() + "#s" + i);
    }
    return new StatementIdIndex(method.getSignature().toString(), ordered, ids);
  }

  String idFor(Stmt stmt) {
    return stmtToId.get(stmt);
  }

  List<Stmt> orderedStatements() {
    return orderedStatements;
  }
}
```

- [ ] **Step 4: Thread stmt IDs into xtrace CFG stmt emission**

```java
StatementIdIndex stmtIds = StatementIdIndex.create(method);

for (Stmt stmt : block.getStmts()) {
  Map<String, Object> s = new LinkedHashMap<>();
  s.put("line", stmtAnalyzer.stmtLine(stmt));
  s.put("stmtId", stmtIds.idFor(stmt));
  // existing call / assign / branch fields remain unchanged
}
```

- [ ] **Step 5: Add a ForwardTracer test that every emitted stmt has stmtId**

```java
@Test
@SuppressWarnings("unchecked")
void emittedStatementsCarryStmtIds() {
  Map<String, Object> result = ft.buildBlockTrace(processOrderMethod);
  List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");

  blocks.stream()
      .flatMap(block -> ((List<Map<String, Object>>) block.get("stmts")).stream())
      .forEach(stmt -> assertTrue(stmt.containsKey("stmtId")));
}
```

- [ ] **Step 6: Run the stmt ID and ForwardTracer tests to verify they pass**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=StatementIdIndexTest,ForwardTracerTest test
```

Expected:

```text
BUILD SUCCESS
```

- [ ] **Step 7: Commit the stmt ID work**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/StatementIdIndex.java \
  java/bytecode-analysis/src/test/java/tools/bytecode/StatementIdIndexTest.java \
  java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java \
  java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerTest.java
git commit -m "feat(xtrace): add deterministic statement IDs"
```

### Task 3: Serialize Structured Jimple Statements And Source Names

**Files:**
- Create: `java/bytecode-model/src/main/java/tools/bytecode/artifact/StmtToMap.java`
- Create: `java/bytecode-model/src/test/java/tools/bytecode/artifact/StmtToMapTest.java`
- Modify: `java/bytecode-model/src/main/java/tools/bytecode/artifact/ValueToMap.java`

- [ ] **Step 1: Write the failing stmt serialization tests**

```java
class StmtToMapTest {

  @Test
  void serializesIfStmtWithKindTextAndAst() {
    Map<String, Object> result = StmtToMap.convert(ifStmt, Map.of("$stack2", "x"));

    assertEquals("JIfStmt", result.get("stmtKind"));
    assertTrue(result.containsKey("jimple"));
    assertTrue(result.containsKey("ast"));
    assertEquals(Map.of("$stack2", "x"), result.get("sourceNames"));
  }

  @Test
  void serializesAssignFieldReadForImplicitNullUseCases() {
    Map<String, Object> result = StmtToMap.convert(assignStmt, Map.of("$r1", "order"));
    assertEquals("JAssignStmt", result.get("stmtKind"));
    assertTrue(((Map<?, ?>) result.get("ast")).containsKey("rightOp"));
  }
}
```

- [ ] **Step 2: Run the stmt serialization tests to verify they fail**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=StmtToMapTest,ValueToMapTest test
```

Expected:

```text
FAILURE ... cannot find symbol StmtToMap
```

- [ ] **Step 3: Implement statement serialization with per-statement sourceNames**

```java
package tools.bytecode.artifact;

import java.util.LinkedHashMap;
import java.util.Map;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.jimple.common.stmt.JIfStmt;
import sootup.core.jimple.common.stmt.JInvokeStmt;
import sootup.core.jimple.common.stmt.Stmt;

public final class StmtToMap {

  private StmtToMap() {}

  public static Map<String, Object> convert(Stmt stmt, Map<String, String> sourceNames) {
    Map<String, Object> out = new LinkedHashMap<>();
    out.put("stmtKind", stmt.getClass().getSimpleName());
    out.put("jimple", stmt.toString());
    out.put("sourceNames", sourceNames);

    Map<String, Object> ast = new LinkedHashMap<>();
    if (stmt instanceof JIfStmt ifStmt) {
      ast.put("condition", ValueToMap.convert(ifStmt.getCondition()));
    } else if (stmt instanceof JAssignStmt assign) {
      ast.put("leftOp", ValueToMap.convert(assign.getLeftOp()));
      ast.put("rightOp", ValueToMap.convert(assign.getRightOp()));
    } else if (stmt instanceof JInvokeStmt invoke) {
      ast.put("invokeExpr", invoke.getInvokeExpr().map(ValueToMap::convert).orElse(null));
    }
    out.put("ast", ast);
    return out;
  }
}
```

- [ ] **Step 4: Extend ValueToMap for any missing refs/exprs needed by stmt ASTs**

```java
if (value instanceof JInstanceFieldRef ref) {
  Map<String, Object> m = new LinkedHashMap<>();
  m.put("kind", "instance_field_ref");
  m.put("base", convert(ref.getBase()));
  m.put("field", ref.getFieldSignature().toString());
  return m;
}
```

- [ ] **Step 5: Run model serialization tests to verify they pass**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=StmtToMapTest,ValueToMapTest test
```

Expected:

```text
BUILD SUCCESS
```

- [ ] **Step 6: Commit the stmt serialization layer**

```bash
git add java/bytecode-model/src/main/java/tools/bytecode/artifact/StmtToMap.java \
  java/bytecode-model/src/test/java/tools/bytecode/artifact/StmtToMapTest.java \
  java/bytecode-model/src/main/java/tools/bytecode/artifact/ValueToMap.java
git commit -m "feat(model): serialize structured jimple statements"
```

### Task 4: Build And Emit The Statement-AST Sidecar From Xtrace

**Files:**
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/XtraceStmtAstSidecarBuilder.java`
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java`
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java`
- Test: `java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerTest.java`

- [ ] **Step 1: Write the failing integration test for sidecar generation**

```java
@Test
@SuppressWarnings("unchecked")
void sidecarKeysMatchCfgStmtIds() {
  ForwardTracer.TraceArtifacts artifacts =
      new ForwardTracer(bytecodeTracer).traceForwardArtifacts(
          "com.example.app.OrderService", "processOrder", FilterConfig.load(null));

  Map<String, Object> cfg = artifacts.cfg();
  Map<String, Object> sidecar = artifacts.stmtAst();

  List<String> stmtIds = collectStmtIds(cfg);
  Map<String, Object> statements = (Map<String, Object>) sidecar.get("statements");

  assertTrue(stmtIds.stream().allMatch(statements::containsKey));
}
```

- [ ] **Step 2: Run the ForwardTracer tests to verify the sidecar test fails**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=ForwardTracerTest test
```

Expected:

```text
FAILURE ... cannot find symbol traceForwardArtifacts
```

- [ ] **Step 3: Implement the sidecar builder around shared stmt IDs**

```java
final class XtraceStmtAstSidecarBuilder {

  Map<String, Object> build(
      String rootSig,
      Map<String, SootMethod> methods,
      Map<String, StatementIdIndex> stmtIndexes,
      Map<String, Map<String, String>> sourceNamesByStmtId) {

    Map<String, Object> statements = new LinkedHashMap<>();
    for (Map.Entry<String, SootMethod> entry : methods.entrySet()) {
      String methodSig = entry.getKey();
      StatementIdIndex index = stmtIndexes.get(methodSig);
      for (Stmt stmt : index.orderedStatements()) {
        String stmtId = index.idFor(stmt);
        statements.put(
            stmtId,
            Map.of(
                "stmtId", stmtId,
                "methodSignature", methodSig,
                "line", stmtAnalyzer.stmtLine(stmt),
                "stmtKind", stmt.getClass().getSimpleName(),
                "jimple", stmt.toString(),
                "ast", StmtToMap.convert(stmt, sourceNamesByStmtId.getOrDefault(stmtId, Map.of()))));
      }
    }
    return Map.of("metadata", Map.of("tool", "xtrace-stmt-ast", "root", rootSig), "statements", statements);
  }
}
```

- [ ] **Step 4: Teach ForwardTracer to return both artifacts from one run**

```java
record TraceArtifacts(Map<String, Object> cfg, Map<String, Object> stmtAst) {}

public TraceArtifacts traceForwardArtifacts(String fromClass, String fromMethod, FilterConfig filter)
    throws IOException {
  // existing discovery/build logic
  // build cfg envelope
  // build stmt index map once
  // build sidecar from the same method set
  return new TraceArtifacts(cfgEnvelope, stmtAstSidecar);
}
```

- [ ] **Step 5: Update XtraceCommand to write both files**

```java
ForwardTracer.TraceArtifacts artifacts =
    entryPoint.fromMethod != null
        ? new ForwardTracer(tracer).traceForwardArtifacts(fromClass, entryPoint.fromMethod, filter)
        : new ForwardTracer(tracer).traceForwardArtifacts(fromClass, entryPoint.fromLine, filter);

writeJson(cfgOutput, artifacts.cfg(), "CFG output");
writeJson(stmtAstOutput, artifacts.stmtAst(), "Stmt AST output");
```

- [ ] **Step 6: Run the ForwardTracer-focused tests to verify they pass**

Run:

```bash
mvn -q -f java/pom.xml -Dtest=ForwardTracerTest test
```

Expected:

```text
BUILD SUCCESS
```

- [ ] **Step 7: Commit dual-artifact xtrace emission**

```bash
git add java/bytecode-analysis/src/main/java/tools/bytecode/XtraceStmtAstSidecarBuilder.java \
  java/bytecode-analysis/src/main/java/tools/bytecode/ForwardTracer.java \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/XtraceCommand.java \
  java/bytecode-analysis/src/test/java/tools/bytecode/ForwardTracerTest.java
git commit -m "feat(xtrace): emit statement AST sidecar"
```

### Task 5: Update E2E Tests And Documentation

**Files:**
- Create: `test-fixtures/tests/test_xtrace_stmt_ast_sidecar.sh`
- Modify: `test-fixtures/tests/test_xtrace_forward.sh`
- Modify: `test-fixtures/tests/test_xtrace_exception.sh`
- Modify: `test-fixtures/tests/test_xtrace_nested_exception.sh`
- Modify: `test-fixtures/tests/test_xtrace_forward_filter.sh`
- Modify: `test-fixtures/tests/test_xtrace_edges_pipeline.sh`
- Modify: `test-fixtures/tests/test_ftrace_inter_slice.sh`
- Modify: `test-fixtures/tests/test_full_pipeline.sh`
- Modify: `test-fixtures/tests/test_prolog_runner_e2e.sh`
- Modify: `README.md`
- Modify: `CHEATSHEET.md`

- [ ] **Step 1: Write the failing e2e sidecar test**

```bash
#!/usr/bin/env bash
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "xtrace stmt AST sidecar"

$B xtrace --call-graph "$OUT/callgraph.json" \
  --from com.example.app.ReachingConditionsFixture \
  --from-method branchThenSink \
  --cfg-output "$OUT/forward.json" \
  --stmt-ast-output "$OUT/stmt-ast.json"

assert_json_contains "$OUT/forward.json" \
  '.trace.blocks[].stmts[] | has("stmtId")' \
  "xtrace cfg statements include stmtId"

assert_json_contains "$OUT/stmt-ast.json" \
  '.statements | length > 0' \
  "stmt AST sidecar has statement entries"

report
```

- [ ] **Step 2: Run the new sidecar e2e test to verify it fails**

Run:

```bash
bash test-fixtures/tests/test_xtrace_stmt_ast_sidecar.sh
```

Expected:

```text
FAILED ... unknown option --cfg-output
```

- [ ] **Step 3: Update existing xtrace shell tests to use dual outputs**

```bash
$B xtrace --call-graph "$OUT/callgraph.json" \
  --from com.example.app.OrderService \
  --from-method processOrder \
  --cfg-output "$OUT/fp-xtrace.json" \
  --stmt-ast-output "$OUT/fp-xtrace-stmt-ast.json"
```

- [ ] **Step 4: Update README and CHEATSHEET examples and schema docs**

```markdown
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmt-ast.json

The CFG artifact remains `{trace, refIndex}`. Each `blocks[].stmts[]` entry now carries `stmtId`.
The statement-AST sidecar is a separate JSON file keyed by statement ID.
```

- [ ] **Step 5: Run the targeted xtrace and pipeline e2e tests**

Run:

```bash
bash test-fixtures/tests/test_xtrace_forward.sh
bash test-fixtures/tests/test_xtrace_exception.sh
bash test-fixtures/tests/test_xtrace_stmt_ast_sidecar.sh
bash test-fixtures/tests/test_ftrace_inter_slice.sh
bash test-fixtures/tests/test_full_pipeline.sh
```

Expected:

```text
All tests passed.
```

- [ ] **Step 6: Run the full Maven test suite for touched Java modules**

Run:

```bash
mvn -q -f java/pom.xml test
```

Expected:

```text
BUILD SUCCESS
```

- [ ] **Step 7: Commit the docs and e2e updates**

```bash
git add test-fixtures/tests/test_xtrace_stmt_ast_sidecar.sh \
  test-fixtures/tests/test_xtrace_forward.sh \
  test-fixtures/tests/test_xtrace_exception.sh \
  test-fixtures/tests/test_xtrace_nested_exception.sh \
  test-fixtures/tests/test_xtrace_forward_filter.sh \
  test-fixtures/tests/test_xtrace_edges_pipeline.sh \
  test-fixtures/tests/test_ftrace_inter_slice.sh \
  test-fixtures/tests/test_full_pipeline.sh \
  test-fixtures/tests/test_prolog_runner_e2e.sh \
  README.md \
  CHEATSHEET.md
git commit -m "test: update xtrace flows for stmt AST sidecar"
```

## Self-Review

Spec coverage check:
- dual mandatory outputs: Task 1
- deterministic global stmt IDs: Task 2
- structured sidecar with Jimple AST: Tasks 3 and 4
- per-statement best-effort source-name mapping: Task 3 and Task 4
- additive `stmtId` in CFG artifact: Task 2
- test and doc fallout: Task 5

Placeholder scan:
- no `TODO`/`TBD`
- every task includes exact file paths, commands, and expected outcomes

Type consistency:
- one ID scheme only: `<methodSignature>#sN`
- `stmtId` is the join key in both CFG and sidecar
- output flags are named `--cfg-output` and `--stmt-ast-output` throughout

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-05-12-xtrace-stmt-ast-sidecar.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?
