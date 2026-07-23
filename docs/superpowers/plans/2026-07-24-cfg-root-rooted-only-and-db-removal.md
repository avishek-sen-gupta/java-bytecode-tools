# cfg-root Rooted-Only Rework + DB Path Removal — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Collapse whole-program `cfg-index` + Python `cfg-root` into one rooted-only Java `cfg-root` that emits the `{trace, refIndex}` envelope, re-source `reaching-conditions`' IR from a SootUp-emitted JSON sidecar, and delete the entire DuckDB program-model path.

**Architecture:** The rooted CFG walk already exists (`RootedDiscovery`); the change makes `--from` mandatory, has the command emit the envelope directly (absorbing Python `cfg-root`'s job), adds an opt-in `--ir-output` sidecar reusing `StatementRowExtractor`, points `reaching-conditions` at that sidecar, then removes the now-orphaned whole-program mode and DB infrastructure. Because the whole program is never materialized, the OOM cannot occur.

**Tech Stack:** Java 21 / SootUp 2.0.0 / picocli / Jackson (Maven, reactor rooted at `java/`); Python 3.13 / pytest / argparse (uv); bash E2E (`test-fixtures/run-e2e.sh`).

## Global Constraints

- **Build/test Java from `java/`:** `cd java && mvn -pl bytecode-cli -am test` (reactor is rooted at `java/`, NOT repo root — `-pl java/bytecode-cli` fails).
- **Build/test Python from `python/`:** `cd python && uv run pytest <path>`.
- **No static methods in Java.** Instance methods + DI only.
- **FP style.** Immutable values in the functional core; mutation only in the imperative shell.
- **TDD mandatory.** Failing test first, observe it fail, then implement. A behaviour change with no test change means nothing changed.
- **Never bypass pre-commit hooks** (`--no-verify`). They run the full Java + Python + E2E suite plus formatters (google-java-format, Black). A cross-language change that breaks a schema must land as ONE commit — do not split a breaking schema change across commits.
- **Before each commit:** `git diff --cached --name-only` and read it.
- **Ordering is load-bearing:** Unit 2 (IR re-sourcing) MUST land before Unit 3 (DB deletion) — `reaching_conditions.py` imports `StatementRow, stmts_in` from `db_index.index_db` until re-sourced.
- **Envelope shape (verbatim from Python `build_envelope`, cfg_root.py:126):** `trace` = the root method's `MethodCfg` plus `"fromClass"` and `"fromLine"`; `refIndex` = every reachable method **except the root**.
- **Sidecar entry shape (verbatim from `load_ir_from_db`, reaching_conditions.py):** keyed by `stmtId`, each value `{"stmtKind": str, "jimple": str, "ast": <object>, "sourceNames": {}, "methodSignature": str, "line": int}`. `ast` is a JSON **object**, not a string.
- **Fixture:** `test-fixtures/classes` (prefix `com.example.app`); root used by existing cfg tests is `<com.example.app.OrderService: java.lang.String processOrder(int)>`.

---

## File Structure

- `java/bytecode-cli/.../cli/CfgIndexCommand.java` → renamed `CfgRootCommand.java` (`name = "cfg-root"`, `--from` mandatory, `--ir-output` added, whole-program branch deleted).
- `java/bytecode-cli/.../cli/CLI.java` — subcommand registration + banner text.
- `java/bytecode-analysis/.../ForwardTracer.java` — `emitCfgIndex` → emits envelope; `writeCfgIndex` (whole-program) deleted.
- `java/bytecode-analysis/.../index/IrSidecarWriter.java` (new) — emits the `{stmtId → IR}` JSON via `StatementRowExtractor`.
- `python/org/mojo/tools/reaching_conditions.py` — `--db`→`--ir`; DB loaders → sidecar-dict loaders; drop `duckdb`/`db_index` imports.
- `python/org/mojo/tools/cfg_root.py` — **deleted** (logic absorbed into Java).
- DB path (Unit 3, all deleted): `BuildIndexCommand.java`, `IndexBuilder.java`, `TsvTableWriter.java`, `CfgBlockRowExtractor.java`, `UsageRowExtractor.java`, `python/org/mojo/tools/db_index/`, `scripts/build-index.sh`, `docs/tools/db-index.md`, DB e2e tests.
- Docs/scripts/e2e (Unit 4): `docs/tools/cfg-index.md`→`cfg-root.md`, `tool-order.md`, `CHEATSHEET.md`, `README.md`, `test-fixtures/lib-test.sh`, `test-fixtures/tests/*.sh`.

---

## Unit 1 — cfg-root: rooted-only + envelope emission + rename

### Task 1: Envelope emission from the rooted path

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java` (runRooted call site)
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java`

**Interfaces:**
- Consumes: `DiscoveryResult`, `Map<String,SootMethod> sigToMethod`, `Path output` (as today), plus new `String rootSig, String fromClass, int fromLine`.
- Produces: `emitEnvelope(DiscoveryResult, Map<String,SootMethod>, String rootSig, String fromClass, int fromLine, Path output)` writing `{"trace": {...root MethodCfg..., "fromClass":..., "fromLine":...}, "refIndex": { <sig≠root> : MethodCfg }}`.

- [ ] **Step 1: Write the failing test** — add to `CfgIndexCommandIntegrationTest`:

```java
  @SuppressWarnings("unchecked")
  @Test
  void rootedOutputIsEnvelopeWithTraceAndScopedRefIndex() throws Exception {
    Path cfgOutput = outputDir.resolve("cfg-root.json");
    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix", "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--call-graph", resolveCallGraph().toString(),
                "--from", "com.example.app.OrderService",
                "--from-method", "processOrder",
                "--cfg-output", cfgOutput.toString());
    assertEquals(0, exit);
    Map<String, Object> env = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    assertTrue(env.containsKey("trace"), "envelope must have a trace key");
    assertTrue(env.containsKey("refIndex"), "envelope must have a refIndex key");
    Map<String, Object> trace = (Map<String, Object>) env.get("trace");
    assertEquals("com.example.app.OrderService", trace.get("fromClass"));
    assertEquals(ORDER_SERVICE_SIG, trace.get("methodSignature"));
    Map<String, Object> refIndex = (Map<String, Object>) env.get("refIndex");
    assertFalse(refIndex.containsKey(ORDER_SERVICE_SIG), "root must be excluded from refIndex");
  }
```

- [ ] **Step 2: Run it, confirm failure** — `cd java && mvn -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest`. Expected: FAIL (`no trace key` — current output is flat `{refIndex}`).

- [ ] **Step 3: Implement `emitEnvelope` in `ForwardTracer`.** Reuse the existing parallel build + JSON stream of `emitCfgIndex`, but write the envelope. Replace the body of `emitCfgIndex` (lines ~202-271) so it takes the extra params and writes:

```java
  public void emitEnvelope(
      DiscoveryResult discovery,
      Map<String, SootMethod> sigToMethod,
      String rootSig,
      String fromClass,
      int fromLine,
      Path output)
      throws IOException {
    // Build every MethodCfg in sig order on the pool (identical to the old emitCfgIndex body).
    sigToMethod.values().parallelStream().forEach(SootMethod::getBody);
    int nThreads = Runtime.getRuntime().availableProcessors();
    ExecutorService pool = Executors.newFixedThreadPool(nThreads);
    Map<String, MethodCfg> built = new LinkedHashMap<>();
    List<Map.Entry<String, Future<MethodCfg>>> futures = new ArrayList<>(sigToMethod.size());
    for (String sig : sigToMethod.keySet())
      futures.add(Map.entry(sig, pool.submit(() -> buildMethodCFG(sig, sigToMethod, discovery))));
    pool.shutdown();
    try {
      for (var e : futures) built.put(e.getKey(), e.getValue().get());
    } catch (InterruptedException | ExecutionException e) {
      throw new IOException("CFG build failed: " + e.getMessage(), e);
    }

    MethodCfg rootCfg = built.get(rootSig);
    ObjectMapper om = new ObjectMapper();
    try (JsonGenerator gen =
        om.createGenerator(output.toFile(), com.fasterxml.jackson.core.JsonEncoding.UTF8)) {
      gen.writeStartObject();
      gen.writeFieldName("trace");
      // root MethodCfg with fromClass/fromLine grafted on
      gen.writeStartObject();
      writeMethodCfgFields(gen, om, rootCfg);
      gen.writeStringField("fromClass", fromClass);
      gen.writeNumberField("fromLine", fromLine);
      gen.writeEndObject();
      gen.writeObjectFieldStart("refIndex");
      for (var entry : built.entrySet())
        if (!entry.getKey().equals(rootSig)) gen.writeObjectField(entry.getKey(), entry.getValue());
      gen.writeEndObject();
      gen.writeEndObject();
    }
  }
```

Add a small helper that streams a `MethodCfg`'s own fields (so `fromClass`/`fromLine` can be appended into the same object) — serialize to a tree and copy fields:

```java
  private void writeMethodCfgFields(JsonGenerator gen, ObjectMapper om, MethodCfg cfg)
      throws IOException {
    com.fasterxml.jackson.databind.JsonNode node = om.valueToTree(cfg);
    var it = node.fields();
    while (it.hasNext()) {
      var f = it.next();
      gen.writeFieldName(f.getKey());
      gen.writeTree(f.getValue());
    }
  }
```

- [ ] **Step 4: Wire the call site** in `CfgIndexCommand.runRooted` — replace `forwardTracer.emitCfgIndex(found.discovery(), found.sigToMethod(), cfgOutput);` with:

```java
    forwardTracer.emitEnvelope(
        found.discovery(),
        found.sigToMethod(),
        rootSig,
        root.fromClass(),
        root.fromLine(),
        cfgOutput);
```

If `RootOptions` does not already expose `fromClass()`/`fromLine()` accessors, add them (they return the `--from` value and the `--from-line` value or `0`). Read `RootOptions.java` first and match its field names.

- [ ] **Step 5: Run tests** — `cd java && mvn -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest`. Expected: PASS. Also run the full CLI + analysis suites: `cd java && mvn -pl bytecode-cli -am test` — green.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/RootOptions.java \
        java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java
git commit -m "feat(cfg-index): rooted mode emits the {trace, refIndex} envelope"
```

### Task 2: Make `--from` mandatory; delete whole-program mode

**Files:**
- Modify: `java/bytecode-cli/.../cli/CfgIndexCommand.java` (delete `runWholeProgram`, `indexProjectMethods`; require rooted)
- Modify: `java/bytecode-analysis/.../ForwardTracer.java` (delete `writeCfgIndex`)
- Modify: `java/bytecode-cli/.../cli/CfgIndexCommandIntegrationTest.java` (delete/rewrite whole-program tests)

**Interfaces:**
- Consumes: `RootOptions.isRooted()`.
- Produces: `run()` errors when `--from` is absent.

- [ ] **Step 1: Write the failing test** — replace any whole-program test with:

```java
  @Test
  void requiresFrom() {
    Path cfgOutput = outputDir.resolve("out.json");
    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix", "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--call-graph", resolveCallGraph().toString(),
                "--cfg-output", cfgOutput.toString());
    assertNotEquals(0, exit, "cfg-index without --from must fail");
  }
```

- [ ] **Step 2: Run it, confirm failure** — currently whole-program runs and exits 0. Expected: this test FAILS (exit 0).

- [ ] **Step 3: Implement.** In `CfgIndexCommand.run()`, after `root.validate()`, add:

```java
      if (!root.isRooted()) {
        throw new IllegalArgumentException(
            "cfg-root requires --from (and one of --from-method / --from-line). Whole-program mode"
                + " was removed; roots keep the build bounded to the reachable set.");
      }
```

Delete `runWholeProgram(...)`, `indexProjectMethods(...)`, and the `if (root.isRooted()) … else …` branch (call `runRooted(...)` directly). Delete `ForwardTracer.writeCfgIndex(...)` and its now-unused `assertWholeProgram` call in the deleted branch (keep `assertWholeProgram` on `ForwardTracer` only if still referenced elsewhere — grep; if not, delete it too).

- [ ] **Step 4: Run tests** — `cd java && mvn -pl bytecode-cli -am test`. Expected: PASS. Fix any test that referenced the deleted whole-program path (rewrite to rooted, or delete if it only asserted whole-program behaviour — that is a legitimate deletion, note it in the commit).

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java \
        java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java \
        java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java
git commit -m "feat(cfg-index): require --from; delete whole-program mode"
```

### Task 3: Rename the command cfg-index → cfg-root; delete Python cfg-root

**Files:**
- Rename: `CfgIndexCommand.java` → `CfgRootCommand.java` (class + `name = "cfg-root"`)
- Modify: `CLI.java` (registration + banner)
- Rename test: `CfgIndexCommandIntegrationTest.java` → `CfgRootCommandIntegrationTest.java`; update the `"cfg-index"` argument strings to `"cfg-root"`
- Delete: `python/org/mojo/tools/cfg_root.py` and its test `python/tests/test_cfg_root*.py` (whichever assert the Python envelope/scoping — the Java integration test now covers envelope shape)

**Interfaces:**
- Produces: CLI subcommand `cfg-root`; no `cfg-index` subcommand remains.

- [ ] **Step 1: Rename the Java command.** In `CfgRootCommand.java` set `name = "cfg-root"` and update the `@Command` description to rooted-only wording. In `CLI.java` replace `CfgIndexCommand.class` with `CfgRootCommand.class` and update the `"Subcommands: … cfg-index …"` banner and the `"cfg-index output feeds into …"` line to `cfg-root`.

- [ ] **Step 2: Update the integration test** — rename the class/file and change every `"cfg-index"` execute-arg to `"cfg-root"`.

- [ ] **Step 3: Run** — `cd java && mvn -pl bytecode-cli -am test`. Expected: PASS with the renamed command.

- [ ] **Step 4: Delete Python cfg-root.** `git rm python/org/mojo/tools/cfg_root.py` and the cfg_root Python tests. Confirm nothing imports it: `grep -rn "cfg_root\|from org.mojo.tools.cfg_root" python --include=*.py | grep -v /mutants/`. Expected: empty (or only the deleted files).

- [ ] **Step 5: Run Python suite** — `cd python && uv run pytest`. Expected: PASS (nothing depends on the deleted module). If a test imports it, it was a cfg_root test — delete it.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "refactor: rename cfg-index command to cfg-root; delete Python cfg-root"
```

---

## Unit 2 — IR sidecar + reaching-conditions re-sourcing

### Task 4: cfg-root emits the IR sidecar under `--ir-output`

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/index/IrSidecarWriter.java`
- Modify: `java/bytecode-cli/.../cli/CfgRootCommand.java` (add `--ir-output`, invoke writer with the rooted `sigToMethod`)
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/index/IrSidecarWriterTest.java`

**Interfaces:**
- Consumes: `StatementRowExtractor.statementRows(SootMethod)` → `List<List<String>>` with columns `[id, stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id]`.
- Produces: `IrSidecarWriter.write(Collection<SootMethod> methods, Path out)` writing JSON `{ "<stmtId>": {"stmtKind":str,"jimple":str,"ast":<object>,"sourceNames":{},"methodSignature":str,"line":int} }` for **every statement of every method** (full rooted set).

- [ ] **Step 1: Write the failing test:**

```java
package org.mojo.tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class IrSidecarWriterTest {
  @Test
  void writesFullMethodIrKeyedByStmtId(@TempDir Path dir) throws Exception {
    JavaView view =
        new JavaView(
            List.of(new JavaClassPathAnalysisInputLocation("../../test-fixtures/classes")));
    ClassType t = view.getIdentifierFactory().getClassType("com.example.app.OrderService");
    SootMethod m =
        view.getClass(t).orElseThrow().getMethods().stream()
            .filter(x -> x.getName().equals("processOrder") && x.hasBody())
            .findFirst()
            .orElseThrow();
    Path out = dir.resolve("ir.json");
    new IrSidecarWriter().write(List.of(m), out);
    JsonNode root = new ObjectMapper().readTree(out.toFile());
    assertTrue(root.size() > 0, "sidecar must have entries");
    JsonNode first = root.elements().next();
    for (String field :
        List.of("stmtKind", "jimple", "ast", "sourceNames", "methodSignature", "line")) {
      assertTrue(first.has(field), "entry must carry " + field);
    }
    assertTrue(first.get("ast").isObject() || first.get("ast").isNull(), "ast must be an object");
    assertEquals(m.getSignature().toString(), first.get("methodSignature").asText());
  }
}
```

- [ ] **Step 2: Run it, confirm failure** — `cd java && mvn -pl bytecode-analysis test -Dtest=IrSidecarWriterTest`. Expected: FAIL (`IrSidecarWriter` undefined).

- [ ] **Step 3: Implement `IrSidecarWriter`.** Reuse `StatementRowExtractor`; map its row columns to the sidecar entry, parsing `ast` (a JSON string in the row) into a JSON object:

```java
package org.mojo.tools.bytecode.index;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Path;
import java.util.Collection;
import java.util.List;
import sootup.core.model.SootMethod;

/** Emits the reaching-conditions IR sidecar: {stmtId -> {stmtKind, jimple, ast, sourceNames,
 *  methodSignature, line}} over the full statement list of every given method. */
public class IrSidecarWriter {

  private final StatementRowExtractor extractor = new StatementRowExtractor();
  private final ObjectMapper om = new ObjectMapper();

  public void write(Collection<SootMethod> methods, Path out) throws IOException {
    try (JsonGenerator gen = om.createGenerator(out.toFile(), JsonEncoding.UTF8)) {
      gen.writeStartObject();
      for (SootMethod method : methods) {
        for (List<String> row : extractor.statementRows(method)) {
          // columns: id, stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id
          String stmtId = row.get(1);
          gen.writeObjectFieldStart(stmtId);
          gen.writeStringField("stmtKind", row.get(5));
          gen.writeStringField("jimple", row.get(6));
          gen.writeFieldName("ast");
          gen.writeTree(om.readTree(row.get(7))); // ast string -> embedded object
          gen.writeObjectFieldStart("sourceNames");
          gen.writeEndObject();
          gen.writeStringField("methodSignature", row.get(2));
          gen.writeNumberField("line", Integer.parseInt(row.get(4)));
          gen.writeEndObject();
        }
      }
      gen.writeEndObject();
    }
  }
}
```

- [ ] **Step 4: Run the test** — `cd java && mvn -pl bytecode-analysis test -Dtest=IrSidecarWriterTest`. Expected: PASS.

- [ ] **Step 5: Wire `--ir-output` into `CfgRootCommand`.** Add the option and call the writer with the rooted method set (from `found.sigToMethod()`):

```java
  @Option(names = "--ir-output", description = "Also write the reaching-conditions IR sidecar here")
  Path irOutput;
```

In `runRooted`, after `emitEnvelope(...)`:

```java
    if (irOutput != null) {
      new org.mojo.tools.bytecode.index.IrSidecarWriter()
          .write(found.sigToMethod().values(), irOutput);
    }
```

- [ ] **Step 6: Run the full Java suite** — `cd java && mvn -pl bytecode-cli -am test`. Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/index/IrSidecarWriter.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/index/IrSidecarWriterTest.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgRootCommand.java
git commit -m "feat(cfg-root): --ir-output emits reaching-conditions IR sidecar from SootUp"
```

### Task 5: reaching-conditions reads the sidecar (`--ir`) instead of the DB (`--db`)

**Files:**
- Modify: `python/org/mojo/tools/reaching_conditions.py`
- Test: `python/tests/test_reaching_conditions.py` (if absent, create; assert against the sidecar path)

**Interfaces:**
- Consumes: sidecar JSON `{stmtId → {stmtKind, jimple, ast, sourceNames, methodSignature, line}}`.
- Produces: identical reaching-condition output to the DB path.

The two DB loaders to replace, both keyed off the sidecar dict instead of `duckdb`:

- `load_ir_from_db(db, needed_ids)` → `load_ir_from_sidecar(sidecar, needed_ids)`: filter the sidecar dict to `needed_ids`.
- `load_stack_def_index_from_db(db, method_sigs)` → `load_stack_def_index_from_sidecar(sidecar, method_sigs)`: iterate sidecar entries whose `methodSignature` ∈ `method_sigs` (this is why the sidecar must be the **full** rooted set — see below).

- [ ] **Step 1: Write the failing test** — a cross-slice `$stack` case is mandatory (spec verification):

```python
def test_stack_def_index_covers_statements_outside_the_slice():
    from org.mojo.tools.reaching_conditions import load_stack_def_index_from_sidecar

    # method M has a $stack def at s2 that a slice keeping only s5 would drop
    sidecar = {
        "<M: void f()>#s2": {
            "stmt_kind": "JAssignStmt", "stmtKind": "JAssignStmt",
            "jimple": "$stack1 = a + b",
            "ast": {"leftOp": {"name": "$stack1"}},
            "sourceNames": {}, "methodSignature": "<M: void f()>", "line": 2,
        },
        "<M: void f()>#s5": {
            "stmtKind": "JIfStmt", "jimple": "if $stack1 > 0 goto s9",
            "ast": {}, "sourceNames": {}, "methodSignature": "<M: void f()>", "line": 5,
        },
    }
    index = load_stack_def_index_from_sidecar(sidecar, frozenset({"<M: void f()>"}))
    assert index == {"$stack1": "a + b"}
```

- [ ] **Step 2: Run it, confirm failure** — `cd python && uv run pytest tests/test_reaching_conditions.py::test_stack_def_index_covers_statements_outside_the_slice -q`. Expected: FAIL (`load_stack_def_index_from_sidecar` undefined).

- [ ] **Step 3: Implement.** Replace the two DB loaders and rewrite `main()`'s DB block. New loaders (note `_stack_var_lhs` currently reads `row["ast"]` as a JSON string — sidecar `ast` is already a dict, so drop the `json.loads`):

```python
def load_ir_from_sidecar(
    sidecar: dict[str, dict], needed_ids: frozenset[str]
) -> dict[str, dict]:
    """IR entries for the needed stmtIds, from the JSON sidecar."""
    return {sid: sidecar[sid] for sid in needed_ids if sid in sidecar}


def _stack_var_lhs_entry(entry: dict) -> str:
    """$-prefixed LHS name from a JAssignStmt sidecar entry, or '' if not applicable."""
    if entry.get("stmtKind") != "JAssignStmt":
        return ""
    ast = entry.get("ast") or {}
    return ast.get("leftOp", {}).get("name", "")


def load_stack_def_index_from_sidecar(
    sidecar: dict[str, dict], method_sigs: frozenset[str]
) -> dict[str, str]:
    """{$var: rhs_jimple} across ALL JAssignStmts of method_sigs — including statements a
    slice drops. Requires the sidecar to cover the full method, not the sliced subset."""
    return {
        lhs: entry["jimple"].split(" = ", 1)[1]
        for entry in sidecar.values()
        if entry.get("methodSignature") in method_sigs
        for lhs in [_stack_var_lhs_entry(entry)]
        if lhs.startswith("$") and " = " in entry.get("jimple", "")
    }
```

In `main()`: replace the `--db` argument with `--ir` (`type=Path, required=True, help="IR sidecar JSON from cfg-root --ir-output"`); replace the `duckdb.connect(...)` block with `sidecar = json.loads(args.ir.read_text())`, then `ir_sidecar = load_ir_from_sidecar(sidecar, needed_ids)` and `stack_def_index = load_stack_def_index_from_sidecar(sidecar, method_sigs)`. Delete `import duckdb` and `from org.mojo.tools.db_index.index_db import StatementRow, stmts_in`.

- [ ] **Step 4: Run tests** — `cd python && uv run pytest tests/test_reaching_conditions.py -q`. Expected: PASS. Then `cd python && uv run pyright org/mojo/tools/reaching_conditions.py` — no unresolved-import errors (duckdb/db_index gone).

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/reaching_conditions.py python/tests/test_reaching_conditions.py
git commit -m "feat(reaching-conditions): source IR from cfg-root --ir sidecar, drop DuckDB"
```

### Task 6: End-to-end IR parity (the gate that re-sourcing is faithful)

**Files:**
- Modify: `test-fixtures/tests/test_reaching_conditions.sh` (drive from `cfg-root --ir-output` instead of the DB)

- [ ] **Step 1: Rewrite the e2e** to run `buildcg --from` → `cfg-root --from … --ir-output ir.json` → `xtrace-slice` → `reaching-conditions --cfg sliced.json --ir ir.json`, on a fixture slice **whose kept condition references a `$stack` temporary defined outside the slice** (grep the fixture for such a method; if none exists, add one to `test-fixtures/classes` sources and recompile per the fixture build step). Assert the produced reaching conditions equal the known-good expected output.

- [ ] **Step 2: Prove the gate can fail** — corrupt one `ast` entry in `ir.json` (e.g. blank a `leftOp.name`) and confirm the e2e assertion FAILS. Revert.

- [ ] **Step 3: Run the E2E suite** — `test-fixtures/run-e2e.sh` (or the single test). Expected: PASS, with the cross-slice `$stack` correctly resolved from the sidecar.

- [ ] **Step 4: Commit**

```bash
git add test-fixtures/tests/test_reaching_conditions.sh
git commit -m "test(e2e): reaching-conditions parity via cfg-root --ir sidecar, cross-slice \$stack"
```

---

## Unit 3 — delete the orphaned DB path (only after Unit 2 is green)

### Task 7: Remove the Java DB infrastructure

**Files (delete):** `BuildIndexCommand.java`, `IndexBuilder.java`, `TsvTableWriter.java`, `CfgBlockRowExtractor.java`(+test), `UsageRowExtractor.java`(+test), `schema.sql`, `BuildIndexCommandIntegrationTest.java`; **modify:** `CLI.java` (drop `BuildIndexCommand.class` + banner), `scripts/build-index.sh` (delete).

- [ ] **Step 1: Confirm no live references outside the DB path.** `grep -rn "IndexBuilder\|CfgBlockRowExtractor\|UsageRowExtractor\|TsvTableWriter\|BuildIndexCommand" java --include=*.java` (from repo root; if zsh globbing fails, drop `--include`). Every hit must be inside a file being deleted, or `CLI.java`. **`StatementRowExtractor` and `JimpleStmtJsonSerializer` must NOT appear as deletions** — they were relocated into `IrSidecarWriter` (Task 4) and stay.

- [ ] **Step 2: Delete** the files, remove `BuildIndexCommand.class` from `CLI.java` subcommands + banner, `git rm scripts/build-index.sh`.

- [ ] **Step 3: Build** — `cd java && mvn -pl bytecode-cli -am test`. Expected: PASS with no dangling references. If `StatementRowExtractor` referenced a now-deleted class, that's a finding — it should only depend on `JimpleStmtJsonSerializer`/`StmtAnalyzer`/`StatementIdIndex`; fix by keeping those.

- [ ] **Step 4: Commit**

```bash
git add -A
git commit -m "chore: remove Java DuckDB program-model path (build-index, extractors, schema)"
```

### Task 8: Remove the Python DB package and its consumers

**Files (delete):** `python/org/mojo/tools/db_index/` (whole package), DB e2e tests `test-fixtures/tests/test_db_json_calltree_parity.sh` and any other DB-only `.sh`; **verify:** the DB-less `calltree` does not import `db_index`.

- [ ] **Step 1: Confirm each `db_index` module is DB-only.** `grep -rn "db_index\|db_fw_calltree\|calltree_loader\|compare_calltrees" python --include=*.py | grep -v /db_index/ | grep -v /mutants/`. After Task 5, the only remaining hit should be the (deleted-this-task) DB tests. If `calltree.py` or any shipped tool imports `db_index`, STOP — that tool needs re-sourcing first (finding, escalate).

- [ ] **Step 2: Delete** `python/org/mojo/tools/db_index/`, DB e2e tests, and DB console-script entries in `pyproject.toml` (`build-index`, DB calltree, `sanity_check` if wired). `grep -n "db_index\|build_index\|build-index" python/pyproject.toml`.

- [ ] **Step 3: Run Python + pyright** — `cd python && uv run pytest && uv run pyright`. Expected: PASS, no unresolved imports.

- [ ] **Step 4: Run full E2E** — `test-fixtures/run-e2e.sh`. Expected: PASS (no DB tests remain; the reaching-conditions/cfg-root paths are green).

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "chore: remove Python db_index package and DB-only e2e tests"
```

---

## Unit 4 — docs / scripts / CLI sweep

### Task 9: Documentation and script references

**Files:** `docs/tools/cfg-index.md` → `cfg-root.md` (rewrite rooted-only, fold in the old Python `cfg-root.md` envelope description, document `--ir-output`); delete `docs/tools/db-index.md`; update `docs/tool-order.md`, `docs/tools/reaching-conditions.md` (`--db`→`--ir`), `docs/tools/buildcg.md` (consumer list), `CHEATSHEET.md`, `README.md`; update `test-fixtures/lib-test.sh` (single `cfg-root` invocation replacing the `cfg-index | cfg-root` pair) and remaining `test-fixtures/tests/*.sh` that named `cfg-index`.

- [ ] **Step 1: Sweep references.** `grep -rln "cfg-index\|db-index\|build-index\|cfg-root --input\|cfg-root --db\|reaching.*--db" docs/ test-fixtures/ scripts/ CHEATSHEET.md README.md`. For each: rename `cfg-index`→`cfg-root`, collapse `cfg-index … | cfg-root …` pipelines into one `cfg-root --from …`, `--db`→`--ir`, delete DB tool references.

- [ ] **Step 2: Rewrite `docs/tools/cfg-root.md`** as the single rooted tool doc: mandatory `--from`, the `{trace, refIndex}` output, `--ir-output` sidecar, and that it replaces both the old whole-program `cfg-index` and the Python `cfg-root`. `git rm docs/tools/cfg-index.md docs/tools/db-index.md` (content moved).

- [ ] **Step 3: Verify no stale references** — the Step-1 grep returns only intended historical mentions (e.g. spec/plan files under `docs/superpowers/`, which are immutable history and must NOT be edited).

- [ ] **Step 4: Run full E2E once more** — `test-fixtures/run-e2e.sh`. Expected: PASS end-to-end through the reworked pipeline.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "docs: rewrite cfg-root docs rooted-only; drop cfg-index/db-index references"
```

---

## Self-Review

**Spec coverage:** cfg-root rooted-only + envelope → Tasks 1-3. `--ir-output` sidecar (full rooted set) → Task 4. reaching-conditions re-source + full-method/cross-slice `$stack` → Tasks 5-6. Whole-program deletion → Task 2. Python cfg-root deletion → Task 3. DB deletion → Tasks 7-8. Docs/CLI → Task 9. Ordering (Unit 2 before Unit 3) → enforced by task numbering and Task 8 Step 1 guard. Verification gates (envelope equivalence, IR parity proven-failable, no orphans, cross-slice `$stack`) → Tasks 1, 6, 7-8. ✓

**Placeholder scan:** No TBD/TODO; every code step carries code. The two "grep the fixture / add a method if none exists" steps (Task 6 Step 1, Task 5 test) are conditional but state the exact condition and action. ✓

**Type/name consistency:** `emitEnvelope(DiscoveryResult, Map, String, String, int, Path)`, `IrSidecarWriter.write(Collection<SootMethod>, Path)`, sidecar entry keys (`stmtKind/jimple/ast/sourceNames/methodSignature/line`), `load_ir_from_sidecar`/`load_stack_def_index_from_sidecar`/`_stack_var_lhs_entry` all consistent between definition and use. `CfgIndexCommand`→`CfgRootCommand` rename is applied in Tasks 3-4 before Unit 3 references it. ✓

**Open risks carried from the spec (the plan must close, not assume):** Task 2 Step 4 confirms no non-cfg-root consumer of whole-program output; Task 8 Step 1 confirms every `db_index` module is DB-only before deletion. Both are STOP-and-escalate guards, not silent assumptions.
