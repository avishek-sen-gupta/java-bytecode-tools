# Qilin AliasCheck Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire real Qilin pointer-analysis into `FieldDepEnricher` so `--unbounded` emits alias-confirmed `HEAP` edges instead of a conservative always-true stub.

**Architecture:** Change `AliasCheck` to accept SootUp `SootMethod`/`Local` objects; inject a `Function<String, SootMethod>` resolver into `FieldDepEnricher` so it can resolve Jimple receiver-name strings to `Local` objects before calling the check; replace the stub lambda in `DdgInterCfgCommand.buildEnricher` with a real Qilin PTA query (`reachingObjects(...).hasNonEmptyIntersection(...)`).

**Tech Stack:** Java 21, SootUp 2.0.0 (`sootup.core`, `sootup.qilin:2.0.0`), JUnit 5, Maven. Key classes: `qilin.core.PTA`, `qilin.driver.PTAFactory`, `qilin.driver.PTAPattern`, `sootup.core.jimple.basic.Local`, `sootup.core.model.SootMethod`.

**Spec:** `docs/superpowers/specs/2026-05-13-qilin-alias-check-design.md`

---

## File Map

| Action | File |
|--------|------|
| Modify | `java/bytecode-analysis/src/main/java/tools/bytecode/FieldDepEnricher.java` |
| Modify | `java/bytecode-analysis/src/test/java/tools/bytecode/FieldDepEnricherTest.java` |
| Modify | `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java` |

---

### Task 1: Change `AliasCheck` to SootUp types and update `FieldDepEnricher`

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/FieldDepEnricher.java`
- Modify: `java/bytecode-analysis/src/test/java/tools/bytecode/FieldDepEnricherTest.java`

- [ ] **Step 1: Update all test constructors to pass the resolver stub and update lambda param types**

Open `java/bytecode-analysis/src/test/java/tools/bytecode/FieldDepEnricherTest.java`.

Replace every occurrence of:
```java
new FieldDepEnricher((sigA, localA, sigB, localB) -> true)
```
with:
```java
new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null)
```

Replace every occurrence of:
```java
new FieldDepEnricher((sigA, localA, sigB, localB) -> false)
```
with:
```java
new FieldDepEnricher((mA, lA, mB, lB) -> false, sig -> null)
```

There are 7 constructor calls in this file. All of them use either `-> true` or `-> false` lambda bodies — they ignore their parameters, so null locals returned by `sig -> null` are never examined.

- [ ] **Step 2: Run tests to confirm they fail (constructor signature mismatch)**

```bash
cd /home/dev/code/java-bytecode-tools/java && mvn test -pl bytecode-analysis -q 2>&1 | tail -20
```
Expected: compilation error — `FieldDepEnricher` constructor does not yet accept two arguments.

- [ ] **Step 3: Update `FieldDepEnricher` — change `AliasCheck`, add resolver, add `resolveLocal` helper**

Replace the entire content of `java/bytecode-analysis/src/main/java/tools/bytecode/FieldDepEnricher.java` with:

```java
package tools.bytecode;

import java.util.List;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import sootup.core.jimple.basic.Local;
import sootup.core.model.SootMethod;
import tools.bytecode.artifact.DdgEdge;
import tools.bytecode.artifact.DdgGraph;
import tools.bytecode.artifact.DdgNode;
import tools.bytecode.artifact.HeapEdge;

public class FieldDepEnricher {

  @FunctionalInterface
  public interface AliasCheck {
    boolean test(SootMethod methodA, Local localA, SootMethod methodB, Local localB);
  }

  // Read:  "$count = receiver.<com.example.A: int f>"
  private static final Pattern FIELD_READ =
      Pattern.compile("^([\\w$][\\w$]*) = ([\\w$][\\w$]*)\\.<(.+)>$");

  // Write: "receiver.<com.example.A: int f> = val"
  private static final Pattern FIELD_WRITE =
      Pattern.compile("^([\\w$][\\w$]*)\\.(<.+>) = ([\\w$][\\w$]*)$");

  private final AliasCheck aliasCheck;
  private final Function<String, SootMethod> methodLookup;

  public FieldDepEnricher(AliasCheck aliasCheck, Function<String, SootMethod> methodLookup) {
    this.aliasCheck = aliasCheck;
    this.methodLookup = methodLookup;
  }

  public DdgGraph enrich(DdgGraph ddg, Set<String> inScopeMethodSigs) {
    List<DdgEdge> heapEdges =
        ddg.nodes().stream()
            .filter(readNode -> inScopeMethodSigs.contains(readNode.method()))
            .flatMap(readNode -> matchFieldRead(readNode, ddg, inScopeMethodSigs))
            .toList();

    List<DdgEdge> allEdges = Stream.concat(ddg.edges().stream(), heapEdges.stream()).toList();
    return new DdgGraph(ddg.nodes(), allEdges);
  }

  private Stream<DdgEdge> matchFieldRead(
      DdgNode readNode, DdgGraph ddg, Set<String> inScopeMethodSigs) {
    Matcher readMatcher = FIELD_READ.matcher(readNode.stmt());
    if (!readMatcher.matches()) return Stream.empty();

    String readReceiver = readMatcher.group(2);
    String fieldSig = "<" + readMatcher.group(3) + ">";

    SootMethod readMethod = methodLookup.apply(readNode.method());
    Local readLocal = resolveLocal(readMethod, readReceiver);

    return ddg.nodes().stream()
        .filter(writeNode -> inScopeMethodSigs.contains(writeNode.method()))
        .flatMap(
            writeNode -> {
              Matcher writeMatcher = FIELD_WRITE.matcher(writeNode.stmt());
              if (!writeMatcher.matches()) return Stream.empty();
              if (!fieldSig.equals(writeMatcher.group(2))) return Stream.empty();

              SootMethod writeMethod = methodLookup.apply(writeNode.method());
              Local writeLocal = resolveLocal(writeMethod, writeMatcher.group(1));

              if (!aliasCheck.test(writeMethod, writeLocal, readMethod, readLocal))
                return Stream.empty();
              return Stream.of(new DdgEdge(writeNode.id(), readNode.id(), new HeapEdge(fieldSig)));
            });
  }

  private static Local resolveLocal(SootMethod method, String name) {
    if (method == null || !method.hasBody()) return null;
    return method.getBody().getLocals().stream()
        .filter(l -> l.getName().equals(name))
        .findFirst()
        .orElse(null);
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/java && mvn test -pl bytecode-analysis -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS` — all `FieldDepEnricherTest` cases pass.

- [ ] **Step 5: Commit**

```bash
cd /home/dev/code/java-bytecode-tools && git add \
  java/bytecode-analysis/src/main/java/tools/bytecode/FieldDepEnricher.java \
  java/bytecode-analysis/src/test/java/tools/bytecode/FieldDepEnricherTest.java
git commit -m "feat: change AliasCheck to SootUp types and inject method resolver into FieldDepEnricher"
```

---

### Task 2: Wire real Qilin PTA into `DdgInterCfgCommand.buildEnricher`

**Files:**
- Modify: `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java`

- [ ] **Step 1: Replace `buildEnricher` with the Qilin implementation**

Open `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java`.

Replace the existing `buildEnricher` method (lines 59–76) with:

```java
  @SuppressWarnings("unchecked")
  private tools.bytecode.FieldDepEnricher buildEnricher(
      tools.bytecode.BytecodeTracer tracer, Map<String, Object> input) {
    if (!unbounded) {
      return null;
    }

    Map<String, Object> inputMetadata =
        (Map<String, Object>) input.getOrDefault("metadata", Map.of());
    String root = (String) inputMetadata.getOrDefault("root", "");
    if (root.isEmpty()) {
      return null;
    }

    try {
      qilin.core.PTA pta =
          qilin.driver.PTAFactory.createPTA(
              new qilin.driver.PTAPattern("insens"), tracer.getView(), root);
      pta.run();

      tools.bytecode.FieldDepEnricher.AliasCheck check =
          (mA, lA, mB, lB) -> {
            if (lA == null || lB == null) return true; // conservative on unresolved locals
            return pta.reachingObjects(mA, lA)
                .hasNonEmptyIntersection(pta.reachingObjects(mB, lB));
          };

      return new tools.bytecode.FieldDepEnricher(check, tracer::resolveMethod);
    } catch (Exception e) {
      System.err.println("[ddg-inter-cfg] Qilin PTA failed: " + e.getMessage());
      return null;
    }
  }
```

Note: `tracer::resolveMethod` refers to `BytecodeTracer.resolveMethod(String methodSignature)` — the existing public overload at line 99 of `BytecodeTracer.java`.

- [ ] **Step 2: Verify compilation**

```bash
cd /home/dev/code/java-bytecode-tools/java && mvn compile -q 2>&1 | tail -20
```
Expected: `BUILD SUCCESS`. If Qilin classes are not found, check that `sootup.qilin` is listed as a dependency in `java/bytecode-cli/pom.xml` — add it if missing:
```xml
<dependency>
    <groupId>org.soot-oss</groupId>
    <artifactId>sootup.qilin</artifactId>
</dependency>
```

- [ ] **Step 3: Run full test suite**

```bash
cd /home/dev/code/java-bytecode-tools/java && mvn test -q 2>&1 | tail -30
```
Expected: `BUILD SUCCESS`.

- [ ] **Step 4: Commit**

```bash
cd /home/dev/code/java-bytecode-tools && git add \
  java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java
git commit -m "feat: wire Qilin PTA into DdgInterCfgCommand --unbounded flag via FieldDepEnricher"
```

---

## Verification

After both tasks:

1. Full test suite passes: `cd java && mvn test -q`
2. E2E suite passes: `bash test-fixtures/run-e2e.sh`
3. Manual smoke-test with `--unbounded` against a fixture that has aliasing field reads/writes — confirm `HEAP` edges appear only for pairs whose points-to sets intersect
