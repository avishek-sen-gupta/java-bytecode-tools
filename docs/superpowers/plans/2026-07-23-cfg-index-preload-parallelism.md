# cfg-index Parallel Body Pre-Load and Text-Free Source Lines — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `cfg-index` faster by parallelizing the single-threaded `SootMethod.getBody()` pre-load and by not building `Stmt.toString()` strings that `cfg-index` discards — with cfg-index output provably unchanged.

**Architecture:** Two independent commits. Unit 1 adds a text-free `toSourceLines(List<Stmt>)` path in `StmtAnalyzer` and switches `FrameBuilder.buildFrame` to it, dropping per-statement `toString()` (6.5% of CPU). Unit 2 changes the pre-load loop in `ForwardTracer.emitCfgIndex` from serial to `parallelStream()` (63% of wall-clock is that phase). Neither changes cfg-index's output; a scale gate proves it.

**Tech Stack:** Java 21, SootUp 2.0.0, JUnit 5, Maven, google-java-format (via pre-commit).

## Global Constraints

- **Language/build:** Java 21+, Maven. Build a module with `mvn -q -pl java/bytecode-analysis -am install -DskipTests` from repo root; run its tests with `mvn -q -pl java/bytecode-analysis test`.
- **No static methods.** Instance methods + dependency injection only. `StmtAnalyzer` is already an injected instance; keep new methods as instance methods.
- **Functional core.** Pure functions returning immutable values; no mutation-in-loop where a fold/stream reads as clearly. Match the existing style in `StmtAnalyzer` (it uses a sequential fold in `deduplicateToSourceLines` — that idiom is fine to mirror).
- **TDD mandatory.** Failing test first, see it fail, then implement. A behaviour change with no test change means the behaviour did not change.
- **Never bypass pre-commit hooks** (`--no-verify`). They run the full Java + Python + E2E suite plus formatters. `git commit` will reformat and run everything.
- **Before committing:** run `git diff --cached --name-only` and read it.
- **Scale corpus** (used by the manual gate in both units): the repo's own dependency jars. Build the classpath string once:
  ```bash
  cd /home/dev/code/java-bytecode-tools
  ls java/bytecode-cli/target/dependency/*.jar >/dev/null || \
    mvn -q -pl java/bytecode-cli -am dependency:copy-dependencies
  CP=$(python3 -c "import glob;print(':'.join(sorted(glob.glob('java/bytecode-cli/target/dependency/*.jar'))))")
  ```
  13,294 classes / 95,906 methods, no `--prefix`.

---

## File Structure

- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java` — gains `toSourceLines(List<Stmt>)` and a private `toSourceLine(Stmt)`. Existing `buildStmtDetails` / `deduplicateToSourceLines` / `toStmtDetail` untouched (still used by `IntraproceduralSlicer`).
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/FrameBuilder.java` — `buildFrame` calls `toSourceLines` and returns `List.of()` for `stmtDetails`.
- `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java:216-221` — pre-load loop → `parallelStream()`; the comment at lines 209-215 rewritten.
- `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/StmtAnalyzerTest.java` — new `@Nested` class asserting `toSourceLines` equals the old two-step path.

No new files. No changes to `buildcg`, interceptors, or output record schemas.

---

## Task 1: Text-free `toSourceLines` in `StmtAnalyzer`

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/StmtAnalyzerTest.java`

**Interfaces:**
- Consumes: existing `stmtLine(Stmt)`, `extractInvoke(Stmt)` on `StmtAnalyzer`; records `SourceLine(int line, List<String> calls, String branch)` and `StmtDetail`.
- Produces: `List<SourceLine> toSourceLines(List<Stmt> stmts)` — one `SourceLine` per source line, consecutive same-line statements merged, `calls` accumulating call targets in order, `branch` set from `JIfStmt`/`JSwitchStmt`. Byte-for-byte equal to `deduplicateToSourceLines(buildStmtDetails(stmts))` for every input.

The invariant is the whole point: `toSourceLines` must produce exactly what the existing two-step path produces, so cfg-index's `sourceTrace` is unchanged. Note `toSourceLine` must mirror `toStmtDetail`'s call-target derivation exactly — `sig.getDeclClassType().getFullyQualifiedName() + "." + sig.getName()` — and its branch derivation — `JIfStmt` → condition string, `JSwitchStmt` → `"switch"`, else `null`.

- [ ] **Step 1: Write the failing test**

Add this `@Nested` class inside `StmtAnalyzerTest` (before the closing brace at line 163):

```java
  @Nested
  class ToSourceLines {
    @Test
    void equalsDeduplicateOfBuildStmtDetails_onOrderService() {
      List<SourceLine> viaDetails =
          analyzer.deduplicateToSourceLines(analyzer.buildStmtDetails(orderServiceStmts));
      List<SourceLine> direct = analyzer.toSourceLines(orderServiceStmts);
      assertEquals(viaDetails, direct);
    }

    @Test
    void equalsDeduplicateOfBuildStmtDetails_onEveryFixtureMethod() {
      List<SootMethod> methods = new ArrayList<>();
      view
          .getClasses()
          .forEach(c -> c.getMethods().stream().filter(SootMethod::hasBody).forEach(methods::add));
      assertFalse(methods.isEmpty(), "fixture must expose methods, else this test proves nothing");
      int compared = 0;
      for (SootMethod m : methods) {
        List<Stmt> stmts = new ArrayList<>(m.getBody().getStmtGraph().getStmts());
        List<SourceLine> viaDetails =
            analyzer.deduplicateToSourceLines(analyzer.buildStmtDetails(stmts));
        assertEquals(
            viaDetails, analyzer.toSourceLines(stmts), "mismatch for " + m.getSignature());
        compared++;
      }
      assertEquals(methods.size(), compared, "must compare every method with a body");
    }

    @Test
    void doesNotMutateInput() {
      List<Stmt> copy = new ArrayList<>(orderServiceStmts);
      analyzer.toSourceLines(orderServiceStmts);
      assertEquals(copy, orderServiceStmts);
    }
  }
```

`view` and `analyzer` are already static fields on the test class; `getClasses()` is available on the SootUp `JavaView`.

- [ ] **Step 2: Run test to verify it fails**

Run: `mvn -q -pl java/bytecode-analysis test -Dtest=StmtAnalyzerTest`
Expected: FAIL — compilation error `cannot find symbol: method toSourceLines(...)`.

- [ ] **Step 3: Write minimal implementation**

In `StmtAnalyzer.java`, add these two methods (place `toSourceLines` next to `buildStmtDetails`, and the private `toSourceLine(Stmt)` next to the existing `toSourceLine(StmtDetail)` — Java allows the overload). The body reuses the exact merge logic of `deduplicateToSourceLines`, and the derivations from `toStmtDetail`:

```java
  /**
   * Build merged {@link SourceLine}s straight from statements, without materialising {@code
   * Stmt.toString()} for each one. Equivalent to {@code
   * deduplicateToSourceLines(buildStmtDetails(stmts))} but skips the intermediate {@link
   * StmtDetail} (whose {@code jimple} text cfg-index never emits). Used by the cfg-index frame
   * path; the {@code trace} command still uses the StmtDetail path, which keeps the text.
   */
  List<SourceLine> toSourceLines(List<Stmt> stmts) {
    if (stmts.isEmpty()) return List.of();
    List<SourceLine> result = new ArrayList<>();
    for (Stmt stmt : stmts) {
      SourceLine current = toSourceLine(stmt);
      if (!result.isEmpty() && result.get(result.size() - 1).line() == current.line()) {
        result.add(mergeSourceLine(result.remove(result.size() - 1), current));
      } else {
        result.add(current);
      }
    }
    return Collections.unmodifiableList(result);
  }

  private SourceLine toSourceLine(Stmt stmt) {
    Optional<AbstractInvokeExpr> invoke = extractInvoke(stmt);
    List<String> calls =
        invoke
            .map(
                inv -> {
                  var sig = inv.getMethodSignature();
                  return List.of(
                      sig.getDeclClassType().getFullyQualifiedName() + "." + sig.getName());
                })
            .orElse(List.of());
    String branch =
        stmt instanceof JIfStmt
            ? ((JIfStmt) stmt).getCondition().toString()
            : stmt instanceof JSwitchStmt ? "switch" : null;
    return new SourceLine(stmtLine(stmt), calls, branch);
  }
```

And add the two-`SourceLine` merge helper (mirrors `mergeDetail`, but folding a `SourceLine` into a `SourceLine`):

```java
  private SourceLine mergeSourceLine(SourceLine existing, SourceLine next) {
    List<String> newCalls =
        next.calls().isEmpty()
            ? existing.calls()
            : Stream.concat(existing.calls().stream(), next.calls().stream()).toList();
    String branch = next.branch() != null ? next.branch() : existing.branch();
    return new SourceLine(existing.line(), newCalls, branch);
  }
```

`AbstractInvokeExpr`, `JIfStmt`, `JSwitchStmt`, `Optional`, `Collections`, `Stream` are already imported (`import java.util.*;`, `import java.util.stream.Stream;`, `import sootup.core.jimple.common.expr.AbstractInvokeExpr;`, `import sootup.core.jimple.common.stmt.*;`, `import sootup.core.jimple.javabytecode.stmt.JSwitchStmt;` are all present in the file).

- [ ] **Step 4: Run test to verify it passes**

Run: `mvn -q -pl java/bytecode-analysis test -Dtest=StmtAnalyzerTest`
Expected: PASS, including `equalsDeduplicateOfBuildStmtDetails_onEveryFixtureMethod` comparing every fixture method.

- [ ] **Step 5: Prove the equivalence test can fail**

Temporarily break `toSourceLine` — change `"switch"` to `"SWITCH"` — and re-run:
Run: `mvn -q -pl java/bytecode-analysis test -Dtest=StmtAnalyzerTest`
Expected: FAIL on a method containing a switch (a gate that cannot fail is not a gate). Then revert the deliberate break and confirm PASS again. If no fixture method has a switch and the break does NOT fail, that is a finding — the fixture cannot exercise switch branches; note it and rely on the Task 2 scale gate for that path.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/StmtAnalyzerTest.java
git commit -m "feat(cfg-index): add text-free toSourceLines path in StmtAnalyzer"
```
(Pre-commit runs the full suite + formatters. Let it reformat.)

---

## Task 2: Switch `FrameBuilder.buildFrame` to the text-free path

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/FrameBuilder.java`
- Gate (manual, not committed): the scale corpus from Global Constraints.

**Interfaces:**
- Consumes: `StmtAnalyzer.toSourceLines(List<Stmt>)` from Task 1; `CallFrame(String, String, String, int, int, List<SourceLine>, List<StmtDetail>)`.
- Produces: `buildFrame` returning a `CallFrame` whose `sourceTrace` is identical to before and whose `stmtDetails` is `List.of()`. Its only caller, `ForwardTracer.buildMethodCFG`, reads `sourceTrace` and ignores `stmtDetails`.

- [ ] **Step 1: Capture the before-baseline on the scale corpus**

With `CP` set (Global Constraints), and a call graph built:

```bash
mkdir -p /tmp/cfgperf
scripts/bytecode.sh "$CP" buildcg --output /tmp/cfgperf/cg.json 2>/dev/null
BYTECODE_JAVA_OPTS="-Xss4m -Xmx12g" scripts/bytecode.sh "$CP" cfg-index \
  --call-graph /tmp/cfgperf/cg.json --cfg-output /tmp/cfgperf/before.json 2>/tmp/cfgperf/before.log
grep -E "Pre-load done|CFG build\+stream done|Total time" /tmp/cfgperf/before.log
```
Record the three timings. `before.json` is the reference output.

- [ ] **Step 2: Change `buildFrame`**

In `FrameBuilder.buildFrame`, replace the two lines that build details+srcTrace:

```java
    List<StmtDetail> details = stmtAnalyzer.buildStmtDetails(stmts);
    List<SourceLine> srcTrace = stmtAnalyzer.deduplicateToSourceLines(details);
```
with:
```java
    List<SourceLine> srcTrace = stmtAnalyzer.toSourceLines(stmts);
```
and change the returned `details` argument in the `new CallFrame(...)` call to `List.of()`:
```java
    return new CallFrame(methodClass, method.getName(), sig, minL, maxL, srcTrace, List.of());
```
Remove the now-unused `import org.mojo.tools.bytecode.output.StmtDetail;` if the formatter/compiler flags it as unused (`buildFlatFrame` does not use `StmtDetail`, so the import likely becomes unused — let google-java-format or the compiler tell you).

- [ ] **Step 3: Run the analysis module suite**

Run: `mvn -q -pl java/bytecode-analysis test`
Expected: PASS. `CfgDeterminismTest` and `StmtAnalyzerTest` both green. If a test that read `frame.stmtDetails()` from `buildFrame` fails, that is a finding — stop and check whether it was asserting the discarded text; do not weaken it without understanding why.

- [ ] **Step 4: Prove output is unchanged on the scale corpus, with a gate proven able to fail**

Rebuild the CLI classes so the script picks up the change:
```bash
mvn -q -pl java/bytecode-analysis -am install -DskipTests
BYTECODE_JAVA_OPTS="-Xss4m -Xmx12g" scripts/bytecode.sh "$CP" cfg-index \
  --call-graph /tmp/cfgperf/cg.json --cfg-output /tmp/cfgperf/after.json 2>/tmp/cfgperf/after.log
```
Compare order-insensitively (key order is known-unstable and irrelevant):
```bash
python3 - <<'PY'
import json
a=json.load(open('/tmp/cfgperf/before.json'))['refIndex']
b=json.load(open('/tmp/cfgperf/after.json'))['refIndex']
assert a.keys()==b.keys(), f"key set differs: {len(a)} vs {len(b)}"
diff=[k for k in a if a[k]!=b[k]]
print(f"{len(diff)} differing / {len(a)} compared")
PY
```
Expected: `0 differing / 95906 compared`.

**Then prove the gate can fail:** re-run the same comparison with `b` deliberately corrupted (`b[next(iter(b))]['blocks']=[]` before the diff) and confirm it prints a non-zero count. A `0` you never saw turn non-zero is not evidence.

- [ ] **Step 5: Record the timing delta**

```bash
grep -E "Pre-load done|CFG build\+stream done|Total time" /tmp/cfgperf/after.log
```
Expected: `CFG build+stream` phase faster than the before-baseline (this is where the `toString()` cost lived); pre-load unchanged; total lower. Note the numbers in the commit body.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/FrameBuilder.java
git commit -m "perf(cfg-index): drop unused Stmt.toString() from buildFrame

sourceTrace now built via toSourceLines; stmtDetails (only the trace
command reads it) is List.of() on the cfg-index path. Output verified
identical on the 95,906-method corpus: 0 differing / 95906 compared."
```

---

## Task 3: Parallelize the body pre-load in `ForwardTracer`

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java:209-221`
- Gate (manual, not committed): the scale corpus.

**Interfaces:**
- Consumes: nothing new. Same `sigToMethod` map and `SootMethod::getBody`.
- Produces: identical cfg-index output, built with a parallel pre-load.

The current code (lines 209-221):
```java
    // Keep this serial. A parallel pre-load was measured faster (17.0s -> 12.1s on a
    // 15,165-method corpus) but produced output differing from the serial baseline in 10,679 of
    // those methods. SootMethod.getBody() is an unsynchronised per-method memoised Supplier, so
    // concurrent first-touch is not obviously safe, and whether the serial path is even
    // deterministic run-to-run was never established. Do not parallelise this without settling
    // that first.
    log.info("[cfg-index] Pre-loading {} method bodies...", total);
    long t0 = System.currentTimeMillis();
    sigToMethod.values().forEach(SootMethod::getBody);
```

- [ ] **Step 1: Baseline already captured**

Task 2's `after.json` / `after.log` are this task's before-baseline. If starting fresh, re-run Task 2 Step 1 to produce `/tmp/cfgperf/before.json` and timings.

- [ ] **Step 2: Rewrite the comment and parallelize**

Replace lines 209-215 (the `// Keep this serial…` block) with:
```java
    // Parallel pre-load. The "keep this serial" warning that stood here cited a 10,679-method
    // divergence from the serial baseline -- but that baseline's own run-to-run stability had
    // never been checked. It was measured (2026-07-23, 95,906-method corpus): two SERIAL runs in
    // independent JavaViews already diverge in ~6% of methods, identically to serial-vs-parallel,
    // and ONLY in Jimple local names (#l0, #l1, ...) -- 0 structural differences either way
    // (block counts, statement ordinals, lines, invoke signatures, branch conditions all equal).
    // cfg-index never emits local names (see CfgDeterminismTest), so this noise is outside its
    // output surface. Output is verified identical before/after this change on that corpus.
    // SootMethod.getBody() memoises per method; concurrent first-touch of DISTINCT methods is
    // independent work. Measured: pre-load 108s -> 45s.
```
and change the pre-load line to:
```java
    sigToMethod.values().parallelStream().forEach(SootMethod::getBody);
```
Leave the surrounding `log.info` / `t0` timing lines intact — the per-phase timing is what makes this diagnosable.

- [ ] **Step 3: Run the analysis + CLI suites**

Run: `mvn -q -pl java/bytecode-analysis test && mvn -q -pl java/bytecode-cli test`
Expected: PASS. `CfgDeterminismTest`, `StmtAnalyzerTest`, `CfgIndexCommandIntegrationTest` all green.

- [ ] **Step 4: Prove output unchanged on the scale corpus, gate proven able to fail**

```bash
mvn -q -pl java/bytecode-analysis -am install -DskipTests
BYTECODE_JAVA_OPTS="-Xss4m -Xmx12g" scripts/bytecode.sh "$CP" cfg-index \
  --call-graph /tmp/cfgperf/cg.json --cfg-output /tmp/cfgperf/parallel.json 2>/tmp/cfgperf/parallel.log
python3 - <<'PY'
import json
a=json.load(open('/tmp/cfgperf/before.json'))['refIndex']   # Task 2 after.json
b=json.load(open('/tmp/cfgperf/parallel.json'))['refIndex']
assert a.keys()==b.keys(), f"key set differs: {len(a)} vs {len(b)}"
diff=[k for k in a if a[k]!=b[k]]
print(f"{len(diff)} differing / {len(a)} compared")
PY
```
Expected: `0 differing / 95906 compared`. Re-run with a deliberately corrupted `b` to confirm the count goes non-zero.

Note: if Task 2's `after.json` was the reference, rename it so `before.json` here is the *serial-with-Task-2* output, isolating Task 3's effect from Task 2's.

- [ ] **Step 5: Record the timing delta**

```bash
grep -E "Pre-load done|CFG build\+stream done|Total time" /tmp/cfgperf/parallel.log
```
Expected: `Pre-load` phase markedly lower (~108s → ~45s on the reference machine); `Total time` down accordingly.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java
git commit -m "perf(cfg-index): parallelize body pre-load

The pre-load was 63% of cfg-index wall-clock while 9 cores idled. The
prior 'keep serial' comment's cited divergence was pre-existing local-name
nondeterminism (present serial-vs-serial too), not a parallelism bug --
0 structural diffs. Output verified identical on the 95,906-method corpus:
0 differing / 95906 compared. Pre-load 108s -> 45s."
```

---

## Task 4: Documentation touch-up (if warranted)

**Files:**
- Check: `docs/tools/cfg-index.md`

- [ ] **Step 1: Check whether any public behaviour changed**

Run: `grep -n "stmtDetails\|jimple\|Pre-load\|parallel" docs/tools/cfg-index.md`
cfg-index's output schema and CLI are unchanged by all three tasks (only internal timing and an unused in-memory field). If the grep finds nothing describing internals that changed, there is nothing to update — skip to done. If it documents `stmtDetails` as part of cfg-index output (it should not — cfg-index never emitted it), that is a stale-doc finding; fix it in this task's commit.

- [ ] **Step 2: Commit only if changed**

```bash
git add docs/tools/cfg-index.md
git commit -m "docs(cfg-index): <describe the correction>"
```

---

## Self-Review

- **Spec coverage:** Unit 1 (text-free source lines) → Tasks 1-2. Unit 2 (parallel pre-load) → Task 3. Verification (fixture-level equivalence test + scale gate proven able to fail, counts with denominators) → Task 1 Step 5, Task 2 Step 4, Task 3 Step 4. Comment-rewrite requirement → Task 3 Step 2. Out-of-scope items (interceptors, key-order sort, buildFlatFrame, log prefix) → not touched by any task. ✓
- **Placeholder scan:** No TBD/TODO; every code step shows the code; the only conditional step (Task 4) states its decision rule explicitly. ✓
- **Type consistency:** `toSourceLines(List<Stmt>)`, `mergeSourceLine(SourceLine, SourceLine)`, `CallFrame(...)` 7-arg constructor, `SourceLine(int, List<String>, String)` all match their definitions in the current source read during planning. ✓
