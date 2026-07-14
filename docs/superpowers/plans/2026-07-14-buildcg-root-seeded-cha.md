# buildcg Root-Seeded CHA — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let `buildcg` seed CHA from a single root instead of all 15,165 project methods, cutting ~16s per root while producing a forward call tree identical to whole-program.

**Architecture:** CHA seeding becomes `initialize(List.of(root))` instead of `initialize(allMethods)`. The resulting `callgraph.json` carries `seededFrom: ["<sig>"]`; consumers refuse (loudly) any query that graph cannot answer. Bridge detection stays whole-program (it reads a modifier flag, not a body) while body building restricts to the reachable set.

**Tech Stack:** Java 21 + SootUp 2.0.0 + picocli + Jackson; Python 3.13 + pytest; bash E2E.

**Spec:** `docs/superpowers/specs/2026-07-14-buildcg-root-seeded-cha-design.md` (immutable — do not modify).

## Global Constraints

- **The pre-commit hook runs the FULL Java + Python + E2E suite, plus pyright and the formatters.** NEVER bypass it with `--no-verify`. Expect each commit to take several minutes.
- **Read `git diff --cached --name-only` before every commit.** Formatters and `git add -A` sweep in unrelated files.
- **No static methods in Java.** Instance methods + dependency injection only.
- **Python:** no `None` checks, no `Optional` in type hints, functional style, `black`-formatted, pyright-clean.
- **`buildcg` output must remain byte-identical across repeated runs** — an existing guarantee (`d352963`). Do not regress it.
- **`seededFrom` ABSENT means whole-program.** Every existing `callgraph.json` must stay valid and behave exactly as today.
- **A gate that cannot fail is not a gate.** Before trusting any verification, confirm it reports non-zero on a known defect. Print the population beside every count (`0 bad / 169,920 checked`, never bare `0 bad`).
- **Task order is deliberate:** the guards (Task 1) land BEFORE the producer (Task 2), so there is never a commit in which a root-seeded graph can exist but consumers cannot detect it.

---

## File Structure

| File | Responsibility |
|---|---|
| `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/RootOptions.java` | **NEW.** picocli `@Mixin`: the `--from`/`--from-method`/`--from-line` options + validation + root resolution. Shared by `buildcg` and `cfg-index`. |
| `java/bytecode-analysis/.../CallGraphBuilder.java` | Root-seeded CHA; `seededFrom` on `CallGraphResult`; split body scan. |
| `java/bytecode-cli/.../output/CallGraphJsonWriter.java` | Serialise `seededFrom`. |
| `java/bytecode-analysis/.../ForwardTracer.java` | Read `seededFrom`; expose it for the guard. |
| `java/bytecode-cli/.../CfgIndexCommand.java` | Guard: `--from` root must be in `seededFrom`. Adopt `RootOptions`. |
| `java/bytecode-cli/.../BuildCgCommand.java` | Adopt `RootOptions`; pass root to `CallGraphBuilder`. |
| `python/org/mojo/tools/calltree.py` | Guard: forward root must be in `seededFrom`; `--to-*` refused on a seeded graph. |
| `test-fixtures/tests/test_buildcg_rooted.sh` | **NEW.** E2E: rooted buildcg + cfg-index; guard fires. |
| `docs/tools/buildcg.md` | Document `--from` and `seededFrom`. |

---

## Task 1: Consumers understand and enforce `seededFrom`

Nothing produces a seeded graph yet, so these tests use hand-written `callgraph.json` fixtures. This is deliberate: the guard must exist before the producer.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java`
- Modify: `python/org/mojo/tools/calltree.py`
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java`
- Test: `python/tests/test_calltree.py`

**Interfaces produced:**
- `ForwardTracer.CallGraphMaps` gains `List<String> seededFrom()` (empty list = whole-program).
- Python: `calltree.seeded_from(cg_data: dict) -> list[str]` and `calltree.assert_can_answer(cg_data: dict, root_sig: str) -> None`.

- [ ] **Step 1: Write the failing Python tests**

In `python/tests/test_calltree.py`:

```python
class TestSeededGraphGuard:
    """A root-seeded callgraph.json has the SAME schema as a whole-program one but answers
    FEWER questions. Fed a query it cannot answer, it would return well-formed, plausible,
    SILENTLY TRUNCATED output -- the exact trap that got the optional --call-graph fallback
    deleted (33a95a7). It must fail loudly instead.

    The rule is 'root must appear VERBATIM in seededFrom', not 'root must be reachable'.
    A method CHA explored but which has no callees is absent from `callees` -- and so is a
    method CHA never explored. The two are indistinguishable in the output, so a reachability
    check would silently pass the second case.
    """

    def test_absent_seeded_from_means_whole_program(self) -> None:
        from org.mojo.tools.calltree import seeded_from

        assert seeded_from({"callees": {}}) == []

    def test_seeded_from_is_read(self) -> None:
        from org.mojo.tools.calltree import seeded_from

        assert seeded_from({"seededFrom": [SIG_A], "callees": {}}) == [SIG_A]

    def test_whole_program_graph_answers_any_root(self) -> None:
        from org.mojo.tools.calltree import assert_can_answer

        assert_can_answer({"callees": {}}, SIG_B)  # must not raise

    def test_seeded_graph_answers_its_own_root(self) -> None:
        from org.mojo.tools.calltree import assert_can_answer

        assert_can_answer({"seededFrom": [SIG_A], "callees": {}}, SIG_A)  # must not raise

    def test_seeded_graph_REFUSES_a_different_root(self) -> None:
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        with pytest.raises(ValueError, match="root-seeded"):
            assert_can_answer({"seededFrom": [SIG_A], "callees": {}}, SIG_B)

    def test_refusal_names_both_roots_and_the_fix(self) -> None:
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        with pytest.raises(ValueError) as e:
            assert_can_answer({"seededFrom": [SIG_A], "callees": {}}, SIG_B)
        msg = str(e.value)
        assert SIG_A in msg and SIG_B in msg and "buildcg" in msg

    def test_a_root_that_is_merely_REACHABLE_is_still_refused(self) -> None:
        """The unsound rule this guard deliberately rejects. SIG_B is reachable from SIG_A,
        but the graph was not seeded from SIG_B, so it cannot be trusted to hold SIG_B's
        full callee set."""
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        cg = {"seededFrom": [SIG_A], "callees": {SIG_A: [SIG_B]}}
        with pytest.raises(ValueError, match="root-seeded"):
            assert_can_answer(cg, SIG_B)
```

- [ ] **Step 2: Run the tests, verify they fail**

Run: `cd python && uv run pytest tests/test_calltree.py::TestSeededGraphGuard -q`
Expected: FAIL — `ImportError: cannot import name 'seeded_from'`.

- [ ] **Step 3: Implement the Python guard**

In `python/org/mojo/tools/calltree.py`, add near `call_sites_of`:

```python
def seeded_from(cg_data: Mapping[str, object]) -> list[str]:
    """The roots this call graph's CHA was seeded from. EMPTY means whole-program.

    Absent key = whole-program, so every pre-existing callgraph.json stays valid.
    """
    roots = cg_data.get("seededFrom", [])
    return list(roots) if isinstance(roots, list) else []


def assert_can_answer(cg_data: Mapping[str, object], root_sig: str) -> None:
    """Refuse a query this call graph cannot answer.

    A root-seeded graph holds only what its seed roots reach. Asking it about any other root
    returns well-formed, plausible, SILENTLY TRUNCATED output. Refuse loudly instead.

    The rule is membership in `seededFrom`, NOT reachability: a method CHA explored but which
    has no callees is absent from `callees`, and so is a method CHA never explored -- the two
    are indistinguishable in the output, so a reachability check silently passes the second.
    """
    roots = seeded_from(cg_data)
    if not roots or root_sig in roots:
        return
    raise ValueError(
        "this call graph is root-seeded from\n  "
        + "\n  ".join(roots)
        + f"\nIt cannot answer a query rooted at\n  {root_sig}\n"
        "Re-run buildcg with --from for that root, or without --from for a whole-program graph."
    )
```

Wire it into `main()`: after resolving the forward root signature, call
`assert_can_answer(cg_data, root_sig)`. For a BACKWARD query (`--to-class`/`--to-method`), refuse
outright when `seeded_from(cg_data)` is non-empty:

```python
    if (args.to_cls or args.to_method) and seeded_from(cg_data):
        raise SystemExit(
            "backward queries (--to-class/--to-method) need a whole-program call graph; "
            "this one is root-seeded from " + ", ".join(seeded_from(cg_data)) + ". "
            "Re-run buildcg without --from."
        )
```

- [ ] **Step 4: Run the Python tests, verify they pass**

Run: `cd python && uv run pytest tests/test_calltree.py -q`
Expected: PASS (all, including the pre-existing tests).

- [ ] **Step 5: Write the failing Java guard test**

In `CfgIndexCommandIntegrationTest.java`. Note `runCfgIndex` already exists in this class; write a
hand-crafted call graph containing `seededFrom` and point `--call-graph` at it.

```java
  /**
   * A root-seeded call graph must be REFUSED for a root it was not seeded from — loudly, not by
   * silently returning an empty index. The distinction is the entire point of the guard: a
   * truncated-but-well-formed index is indistinguishable from a correct one.
   */
  @Test
  void cfgIndexRefusesASeededGraphForADifferentRoot() throws Exception {
    Path seeded = outputDir.resolve("seeded-cg.json");
    Files.writeString(
        seeded,
        """
        {
          "seededFrom": ["<com.example.app.OrderService: java.lang.String processOrder(int)>"],
          "callees": {}, "callsites": {}, "methodLines": {}
        }
        """);

    IllegalArgumentException e =
        assertThrows(
            IllegalArgumentException.class,
            () ->
                runCfgIndexRooted(
                    seeded,
                    outputDir.resolve("out.json"),
                    "com.example.app.ExceptionService",
                    "handleException"));

    assertTrue(e.getMessage().contains("root-seeded"), e.getMessage());
    assertTrue(e.getMessage().contains("processOrder"), "must name the graph's seed root");
    assertTrue(e.getMessage().contains("buildcg"), "must say how to fix it");
  }

  @Test
  void cfgIndexAcceptsASeededGraphForItsOwnRoot() throws Exception {
    // Same seed root as the query root: allowed. (Empty maps => empty index, but NO throw.)
    Path seeded = outputDir.resolve("seeded-own.json");
    Files.writeString(
        seeded,
        """
        {
          "seededFrom": ["<com.example.app.OrderService: java.lang.String processOrder(int)>"],
          "callees": {}, "callsites": {}, "methodLines": {}
        }
        """);
    assertEquals(
        0,
        runCfgIndexRooted(
            seeded, outputDir.resolve("own.json"), "com.example.app.OrderService", "processOrder"));
  }

  @Test
  void cfgIndexAcceptsAWholeProgramGraphForAnyRoot() throws Exception {
    // No seededFrom => whole-program => any root is fair game. Guards must not break today's use.
    assertEquals(
        0,
        runCfgIndexRooted(
            callGraphPath(),
            outputDir.resolve("whole.json"),
            "com.example.app.OrderService",
            "processOrder"));
  }
```

Add the helper (mirroring the existing `runCfgIndex`):

```java
  private int runCfgIndexRooted(Path callGraph, Path cfgOutput, String fromClass, String fromMethod) {
    return new CommandLine(new BytecodeCommand())
        .execute(
            "--prefix", "com.example.",
            FIXTURE_CLASSES,
            "cfg-index",
            "--call-graph", callGraph.toString(),
            "--cfg-output", cfgOutput.toString(),
            "--from", fromClass,
            "--from-method", fromMethod);
  }
```

- [ ] **Step 6: Run it, verify it fails**

Run: `cd java && mvn -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest`
Expected: FAIL — `cfgIndexRefusesASeededGraphForADifferentRoot` does not throw (no guard exists).

- [ ] **Step 7: Implement the Java guard**

In `ForwardTracer.loadCallGraphMaps`, read the key and carry it on `CallGraphMaps`:

```java
    JsonNode seededNode = root.get("seededFrom");
    List<String> seededFrom = new ArrayList<>();
    if (seededNode != null && seededNode.isArray()) {
      seededNode.forEach(n -> seededFrom.add(n.asText()));
    }
```

Add `List<String> seededFrom` to the `CallGraphMaps` record and populate it. An ABSENT key yields an
empty list, meaning whole-program.

In `CfgIndexCommand.runRooted`, immediately after `String rootSig = root.getSignature().toString();`
and BEFORE the existing `classifier.inProject(rootSig)` check:

```java
    List<String> seededFrom = maps.seededFrom();
    if (!seededFrom.isEmpty() && !seededFrom.contains(rootSig)) {
      throw new IllegalArgumentException(
          "this call graph is root-seeded from\n  "
              + String.join("\n  ", seededFrom)
              + "\nIt cannot answer a query rooted at\n  "
              + rootSig
              + "\nRe-run buildcg with --from for that root, or without --from for a"
              + " whole-program graph.");
    }
```

- [ ] **Step 8: Run the Java tests, verify they pass**

Run: `cd java && mvn -pl bytecode-analysis,bytecode-cli -am test`
Expected: BUILD SUCCESS, 0 failures.

- [ ] **Step 9: Run every suite**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test
cd python && uv run pytest -q --ignore=mutants && uv run pyright org db_index tests j2ee
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```
Expected: all pass. E2E must still be 27/27 — no existing `callgraph.json` has `seededFrom`, so nothing changes.

- [ ] **Step 10: Commit**

```bash
git diff --cached --name-only    # READ THIS before committing
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java \
        java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java \
        python/org/mojo/tools/calltree.py python/tests/test_calltree.py
git commit -m "feat(callgraph): consumers refuse a root-seeded graph they cannot answer

Adds `seededFrom` to the callgraph.json contract. ABSENT means whole-program, so every
existing graph stays valid and behaves exactly as today.

Nothing produces a seeded graph yet -- that is deliberate. The guard lands BEFORE the
producer, so there is never a commit in which a rooted graph can exist but consumers
cannot detect it.

The rule is membership in seededFrom, NOT reachability. A method CHA explored but which
has no callees is absent from `callees` -- and so is a method CHA never explored. The two
are indistinguishable in the output, so a reachability check would silently pass the
second case."
```

---

## Task 2: `buildcg --from` (root-seeded CHA)

**Files:**
- Create: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/RootOptions.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BuildCgCommand.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java` (adopt the mixin)
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderRootedTest.java` (NEW)

**Interfaces consumed:** `ForwardTracer.CallGraphMaps.seededFrom()` (Task 1).
**Interfaces produced:**
- `CallGraphBuilder.buildCallGraph(String rootSig)` — `""` means whole-program.
- `CallGraphResult` gains `List<String> seededFrom` (empty = whole-program).

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderRootedTest.java`:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.*;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Root-seeded CHA must produce a forward call tree IDENTICAL to whole-program, restricted to the
 * reachable set. Verified on jdtcore across 4 roots (4 -> 70,162 edges): 0 missing, 0 extra.
 */
class CallGraphBuilderRootedTest {

  private static final String ROOT =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  private static CallGraphBuilder.CallGraphResult whole;
  private static CallGraphBuilder.CallGraphResult rooted;

  @BeforeAll
  static void buildBoth() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    whole =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph();
    rooted =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph(ROOT);
  }

  /** The set of methods forward-reachable from ROOT in a given graph. */
  private Set<String> reachable(Map<String, List<String>> graph) {
    Set<String> seen = new HashSet<>();
    Deque<String> stack = new ArrayDeque<>(List.of(ROOT));
    while (!stack.isEmpty()) {
      String m = stack.pop();
      if (!seen.add(m)) continue;
      graph.getOrDefault(m, List.of()).forEach(stack::push);
    }
    return seen;
  }

  @Test
  void seededFromNamesTheRoot() {
    assertEquals(List.of(ROOT), rooted.seededFrom());
  }

  @Test
  void wholeProgramHasEmptySeededFrom() {
    assertTrue(whole.seededFrom().isEmpty(), "absent seededFrom means whole-program");
  }

  @Test
  void rootedCalleesAreIdenticalToWholeProgramRestrictedToTheReachableSet() {
    Set<String> reach = reachable(whole.graph());
    Map<String, List<String>> expected =
        whole.graph().entrySet().stream()
            .filter(e -> reach.contains(e.getKey()))
            .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));

    assertEquals(expected.keySet(), rooted.graph().keySet(), "same callers");
    for (String caller : expected.keySet()) {
      assertEquals(
          expected.get(caller), rooted.graph().get(caller), "callees differ for " + caller);
    }
  }

  @Test
  void rootedCallsitesAreIdenticalToWholeProgramRestrictedToTheReachableSet() {
    Set<String> reach = reachable(whole.graph());
    for (String caller : rooted.callsites().keySet()) {
      assertTrue(reach.contains(caller), "rooted graph has an UNREACHABLE caller: " + caller);
      assertEquals(
          whole.callsites().get(caller),
          rooted.callsites().get(caller),
          "call sites differ for " + caller);
    }
    // and nothing reachable was dropped
    for (String caller : reach) {
      if (whole.callsites().containsKey(caller)) {
        assertTrue(
            rooted.callsites().containsKey(caller),
            "rooted graph is MISSING a reachable caller: " + caller);
      }
    }
  }

  @Test
  void rootedBuildIsDeterministic() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    CallGraphBuilder.CallGraphResult again =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph(ROOT);
    assertEquals(rooted.graph(), again.graph());
    assertEquals(rooted.callsites(), again.callsites());
  }

  @Test
  void anUnknownRootFailsLoudly() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    CallGraphBuilder b =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null));
    assertThrows(
        IllegalArgumentException.class, () -> b.buildCallGraph("<com.example.app.Nope: void x()>"));
  }
}
```

- [ ] **Step 2: Run it, verify it fails**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderRootedTest`
Expected: FAIL to COMPILE — `buildCallGraph(String)` and `seededFrom()` do not exist. That is the correct RED.

- [ ] **Step 3: Add `seededFrom` to `CallGraphResult` and the rooted overload**

In `CallGraphBuilder.java`, change the record (line ~93):

```java
  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      Map<String, MethodLineRange> methodLines,
      List<String> seededFrom) {}
```

Keep `buildCallGraph()` as the whole-program entry point and add the rooted overload:

```java
  public CallGraphResult buildCallGraph() {
    return buildCallGraph("");
  }

  /**
   * Build the call graph, optionally seeding CHA from a single root.
   *
   * <p>An EMPTY rootSig means whole-program: CHA is seeded from every non-abstract project method.
   * A non-empty rootSig seeds CHA from that method alone — CHA's cost tracks the REACHABLE SET,
   * not the seed count, so this is ~16s faster on jdtcore and produces an IDENTICAL forward tree.
   *
   * <p>The result is only valid for the roots it was seeded from. That fact is recorded in
   * {@code seededFrom} so consumers can refuse queries the graph cannot answer.
   */
  public CallGraphResult buildCallGraph(String rootSig) {
    ...
    ChaResult cha = buildChaGraph(projectClasses, rootSig);
    ...
    return new CallGraphResult(
        graph,
        Collections.unmodifiableMap(callsites),
        Collections.unmodifiableMap(extras.methodLines()),
        rootSig.isEmpty() ? List.of() : List.of(rootSig));
  }
```

In `buildChaGraph(List<JavaSootClass> projectClasses, String rootSig)`, replace the entry-point
computation (line ~145):

```java
    List<MethodSignature> allProjectMethods =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(m -> m.hasBody() && !m.isAbstract())
            .map(SootMethod::getSignature)
            .collect(Collectors.toList());

    List<MethodSignature> entryPoints;
    if (rootSig.isEmpty()) {
      entryPoints = allProjectMethods;
    } else {
      entryPoints =
          allProjectMethods.stream().filter(s -> s.toString().equals(rootSig)).toList();
      if (entryPoints.isEmpty()) {
        throw new IllegalArgumentException(
            "--from root not found among project methods with bodies: " + rootSig);
      }
      log.info("[buildcg] Root-seeded CHA from: {}", rootSig);
    }

    log.info("[buildcg] Running CHA with {} entry point(s)...", entryPoints.size());
    CallGraph cg = new ClassHierarchyAnalysisAlgorithm(tracer.getView()).initialize(entryPoints);
```

Fix the two other `new CallGraphResult(...)` call sites and every `CallGraphResult` constructor use
in tests to pass the 4th argument.

- [ ] **Step 4: Run it, verify it passes**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderRootedTest`
Expected: PASS, 6/6.

- [ ] **Step 5: Serialise `seededFrom`**

In `CallGraphJsonWriter.write`, emit it FIRST and only when non-empty (so whole-program output is
byte-identical to today — this is the `d352963` guarantee):

```java
    gen.writeStartObject();

    if (!result.seededFrom().isEmpty()) {
      gen.writeArrayFieldStart("seededFrom");
      for (String s : result.seededFrom()) gen.writeString(s);
      gen.writeEndArray();
    }

    gen.writeObjectFieldStart("callees");
    ...
```

- [ ] **Step 6: Create the `RootOptions` mixin**

Create `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/RootOptions.java`. Lift the
options and `validateRootOptions()` verbatim from `CfgIndexCommand` (lines ~48-108) so there is ONE
implementation, not two copies:

```java
package org.mojo.tools.bytecode.cli;

import org.mojo.tools.bytecode.BytecodeTracer;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

/** The --from/--from-method/--from-line entry-point options, shared by buildcg and cfg-index. */
public class RootOptions {

  @Option(
      names = "--from",
      description =
          "Entry-point class (FQCN). When omitted, the whole program is used."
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

  public boolean isRooted() {
    return fromClass != null && !fromClass.isBlank();
  }

  public void validate() {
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

  /** Resolve the root to a SootMethod. Only call when {@link #isRooted()}. */
  public SootMethod resolve(BytecodeTracer tracer) {
    return fromMethod != null && !fromMethod.isBlank()
        ? tracer.resolveMethodByName(fromClass, fromMethod)
        : tracer.resolveMethod(fromClass, fromLine);
  }
}
```

In `BuildCgCommand`, add the mixin and use it:

```java
  @Mixin RootOptions root;

  @Override
  public void run() {
    try {
      root.validate();
      var tracer = createTracer();
      String rootSig = root.isRooted() ? root.resolve(tracer).getSignature().toString() : "";
      CallGraphBuilder.CallGraphResult result =
          new CallGraphBuilder(tracer).buildCallGraph(rootSig);
      ...
```

In `CfgIndexCommand`, replace its three `@Option` fields and `validateRootOptions()` with
`@Mixin RootOptions root;`, and update its uses (`isRooted()` → `root.isRooted()`, the resolve in
`runRooted` → `root.resolve(tracer)`). Do NOT change its behaviour.

- [ ] **Step 7: Run every suite**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test
cd python && uv run pytest -q --ignore=mutants && uv run pyright org db_index tests j2ee
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```
Expected: all pass, E2E 27/27.

- [ ] **Step 8: VERIFY ON A REAL CORPUS — this is NOT optional**

The suite passing is NOT sufficient. A previous change on this codebase passed the entire suite and
still killed cfg-index on jdtcore. Do not suppress stderr.

```bash
cd java && mvn -q -pl bytecode-cli -am package -DskipTests
cd /home/dev/code/java-bytecode-tools
JAR=~/.m2/repository/eclipse/jdtcore/3.1.0/jdtcore-3.1.0.jar
ROOT='<org.eclipse.jdt.internal.compiler.batch.Main: void configure(java.lang.String[])>'

# whole-program, unchanged
time ./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/w-cg.json

# rooted
time ./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg \
    --from org.eclipse.jdt.internal.compiler.batch.Main --from-method configure \
    --output /tmp/r-cg.json

jq -r '.seededFrom' /tmp/r-cg.json                      # must name the root
jq '.callees | length' /tmp/r-cg.json                   # must be << whole-program
jq 'has("seededFrom")' /tmp/w-cg.json                   # must be FALSE for whole-program

# determinism
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg \
    --from org.eclipse.jdt.internal.compiler.batch.Main --from-method configure \
    --output /tmp/r-cg2.json
cmp /tmp/r-cg.json /tmp/r-cg2.json && echo "rooted buildcg BYTE-IDENTICAL across runs"

# the guard fires end-to-end
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" cfg-index --call-graph /tmp/r-cg.json \
    --from org.eclipse.jdt.internal.compiler.parser.Parser --from-method parse \
    --cfg-output /tmp/should-fail.json
# EXPECT: a non-zero exit and an error naming BOTH roots. NOT an empty index.
```

Expected: rooted buildcg ≤ 2s (vs ~18s whole-program); `seededFrom` present only when rooted;
byte-identical across runs; the guard refuses the wrong root.

- [ ] **Step 9: Commit**

```bash
git diff --cached --name-only    # READ THIS
git add java/ && git commit -m "feat(buildcg): --from seeds CHA from a single root

CHA was seeded from every non-abstract project method (15,165 on jdtcore). For a single
root that is waste: CHA's cost tracks the REACHABLE SET, not the seed count.

Measured on jdtcore -- forward tree IDENTICAL to whole-program (0 missing, 0 extra):
  computeSeverity (4 edges)      16,188ms -> 1ms
  Main.configure  (308 edges)    16,299ms -> 4ms
  Main.main       (70,162 edges) 16,687ms -> 1,414ms  (11.8x)

Loading the classpath is still required (~0.5s): dispatch resolution is only sound with a
complete type hierarchy. Seeding CHA from all methods is not. Those two had been conflated.

The --from/--from-method/--from-line options move into a shared RootOptions @Mixin used by
BOTH buildcg and cfg-index -- one implementation, not two copies.

Whole-program output is byte-identical to before: seededFrom is omitted when empty."
```

---

## Task 3: Restrict body building, keep bridge detection whole-program

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java` (`scanBodyExtras`, line ~216)
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderRootedTest.java`

**Interfaces consumed:** `buildCallGraph(String rootSig)` (Task 2).

**Context — the whole point of this task.** `scanBodyExtras` does TWO unrelated things per method:

```java
Body body = method.getBody();                                      // EXPENSIVE (~1.4s total)
int minL = ...; int maxL = ...;                                    // -> methodLines
boolean isBridge = MethodModifier.isBridge(method.getModifiers()); // CHEAP — a modifier flag
```

Bridge detection reads a MODIFIER, not a body. So it stays whole-program (free, complete) while
body building restricts to the reachable set.

Bridges matter because `collapseBridgeMethods` rewrites `Caller -> bridge -> real` into
`Caller -> real`. **If a reachable bridge were missing from `bridgeSigs`, the collapse would
silently not happen** and the rooted graph would carry an edge to `lookup(Object)` where the
whole-program graph carries `lookup(String)`. Different output, no error. The tests below exist to
DOCUMENT that this cannot happen, not to assert it in prose.

The fixture already has a purpose-built bridge: `CovBaseDao` (interface, `Object lookup(String)`),
`CovConcreteDao` (`String lookup(String)` + javac's `Object lookup(String)` bridge), and
`CovService.fetchItem` which dispatches through the interface. Today's whole-program graph collapses
it correctly: `CovService.fetchItem -> CovConcreteDao.lookup(String)`.

- [ ] **Step 1: Write the failing tests**

Append to `CallGraphBuilderRootedTest.java`:

```java
  private static final String COV_ROOT =
      "<com.example.app.CovService: java.lang.Object fetchItem(java.lang.String)>";
  private static final String COV_REAL =
      "<com.example.app.CovConcreteDao: java.lang.String lookup(java.lang.String)>";
  private static final String COV_BRIDGE =
      "<com.example.app.CovConcreteDao: java.lang.Object lookup(java.lang.String)>";

  private CallGraphBuilder.CallGraphResult buildFrom(String rootSig) {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    return new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
        .buildCallGraph(rootSig);
  }

  /**
   * THE test for the body-scan restriction. Rooted at a caller that REACHES a bridge, the
   * collapsed edge must still point at the REAL method. If restricting the body scan ever broke
   * bridge detection, this edge would silently become lookup(Object).
   */
  @Test
  void rootedBuildCollapsesABridgeItReaches() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    List<String> callees = r.graph().getOrDefault(COV_ROOT, List.of());

    assertTrue(callees.contains(COV_REAL), "must point at the REAL method, got: " + callees);
    assertFalse(callees.contains(COV_BRIDGE), "the BRIDGE must have been collapsed away");
    assertFalse(r.graph().containsKey(COV_BRIDGE), "the bridge must not survive as a caller");
  }

  /** ...and identically to whole-program. */
  @Test
  void rootedBridgeCollapseMatchesWholeProgram() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    assertEquals(whole.graph().get(COV_ROOT), r.graph().get(COV_ROOT));
  }

  /**
   * Every method in the rooted graph has a line range. Restricting the body scan must not drop a
   * method the graph actually contains.
   */
  @Test
  void everyMethodInTheRootedGraphHasALineRange() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    for (String caller : r.graph().keySet()) {
      assertTrue(
          r.methodLines().containsKey(caller), "no line range for a caller in the graph: " + caller);
    }
  }

  /** ...and it carries line ranges ONLY for methods it reached — not all 61 fixture methods. */
  @Test
  void rootedMethodLinesIsRestrictedToTheReachableSet() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    assertTrue(
        r.methodLines().size() < whole.methodLines().size(),
        "rooted methodLines ("
            + r.methodLines().size()
            + ") must be a strict subset of whole-program ("
            + whole.methodLines().size()
            + ")");
  }
```

- [ ] **Step 2: Run them, verify which fail**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderRootedTest`
Expected: the three bridge/line-range tests PASS already (bridge detection is whole-program today,
and so is `methodLines`), but `rootedMethodLinesIsRestrictedToTheReachableSet` FAILS — rooted
`methodLines` currently has all 61 fixture methods.

**That is the correct RED**, and it is the point: the bridge tests passing BEFORE the change and
still passing AFTER is exactly the evidence that the restriction does not break bridge collapsing.
Record the before-state.

- [ ] **Step 3: Split `scanBodyExtras`**

In `CallGraphBuilder.java`, change the signature and the loop body:

```java
  /**
   * Scan project method bodies for line ranges and bridge methods.
   *
   * <p>{@code lineRangeScope} restricts the EXPENSIVE part — {@code method.getBody()} — to the
   * methods actually in the graph. An EMPTY scope means all methods (whole-program).
   *
   * <p>BRIDGE DETECTION IS ALWAYS WHOLE-PROGRAM. It reads a modifier flag, not a body, so it is
   * free and cannot be affected by the scope. This matters: {@code collapseBridgeMethods} rewrites
   * {@code Caller -> bridge -> real} into {@code Caller -> real}, and a reachable bridge missing
   * from {@code bridgeSigs} would silently skip that collapse, leaving an edge to the bridge.
   */
  private BodyExtras scanBodyExtras(
      List<JavaSootClass> projectClasses, Set<String> lineRangeScope) {
    ...
                          cls -> {
                            for (SootMethod method : cls.getMethods()) {
                              if (!method.hasBody()) continue;
                              String mSig = method.getSignature().toString();

                              // Whole-program, always: a modifier flag, not a body.
                              if (MethodModifier.isBridge(method.getModifiers())) {
                                bridgeSigs.add(mSig);
                              }

                              // The expensive part: only for methods in scope.
                              if (!lineRangeScope.isEmpty() && !lineRangeScope.contains(mSig)) {
                                continue;
                              }
                              Body body = method.getBody();
                              List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getNodes());
                              ... minL / maxL / methodLines.put(...) as today ...
                            }
                          })
```

Remove the now-duplicated `isBridge` computation further down the loop.

In `buildCallGraph(String rootSig)`, compute the scope from the CHA result and pass it. Include
callers, callees and the root — bridges appear as CALLEES pre-collapse, so this covers them:

```java
    ChaResult cha = buildChaGraph(projectClasses, rootSig);

    Set<String> lineRangeScope = new HashSet<>();
    if (!rootSig.isEmpty()) {
      lineRangeScope.add(rootSig);
      lineRangeScope.addAll(cha.graph().keySet());
      cha.graph().values().forEach(lineRangeScope::addAll);
      lineRangeScope.addAll(cha.callsites().keySet());
    }
    BodyExtras extras = scanBodyExtras(projectClasses, lineRangeScope);
```

- [ ] **Step 4: Run them, verify all pass**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderRootedTest`
Expected: PASS, 10/10 — including the bridge tests, which passed before AND after. That is the
documented non-risk.

- [ ] **Step 5: Run every suite**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test
cd python && uv run pytest -q --ignore=mutants && uv run pyright org db_index tests j2ee
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```
Expected: all pass. Whole-program `buildcg` is unchanged (empty scope = all methods).

- [ ] **Step 6: VERIFY ON jdtcore — byte-identical whole-program, and faster rooted**

```bash
cd java && mvn -q -pl bytecode-cli -am package -DskipTests
cd /home/dev/code/java-bytecode-tools
JAR=~/.m2/repository/eclipse/jdtcore/3.1.0/jdtcore-3.1.0.jar

# whole-program must be BYTE-IDENTICAL to before this task (compare against /tmp/w-cg.json from Task 2)
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/w-cg3.json
cmp /tmp/w-cg.json /tmp/w-cg3.json && echo "whole-program UNCHANGED by the body-scan split"

# rooted is now faster AND smaller
time ./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg \
    --from org.eclipse.jdt.internal.compiler.batch.Main --from-method configure \
    --output /tmp/r-cg3.json
jq '.methodLines | length' /tmp/r-cg3.json    # must be << 15165
jq '.methodLines | length' /tmp/w-cg3.json    # ~15165

# every caller in the rooted graph still has a line range
jq -e '[.callees | keys[]] - [.methodLines | keys[]] | length == 0' /tmp/r-cg3.json \
  && echo "every caller in the graph has a line range"
```

Expected: whole-program byte-identical; rooted ≤ 1s; rooted `methodLines` a strict subset; no caller
missing a line range.

- [ ] **Step 7: Commit**

```bash
git diff --cached --name-only    # READ THIS
git add java/ && git commit -m "perf(buildcg): restrict body building to the reachable set

scanBodyExtras did two unrelated things per method: build the Jimple body (EXPENSIVE, for
line ranges) and read MethodModifier.isBridge (CHEAP — a flag). They now split.

BRIDGE DETECTION STAYS WHOLE-PROGRAM. It reads a modifier, not a body, so it is free and
complete, and collapseBridgeMethods behaves exactly as today. Body building restricts to the
reachable set (~1.4s on jdtcore).

I first claimed restricting the scan risked breaking bridge collapsing. Reading the code
showed the two concerns separate cleanly. The tests DOCUMENT that: rooted at CovService
.fetchItem -- a root that REACHES the CovConcreteDao bridge -- the collapsed edge still points
at the real lookup(String), not the bridge lookup(Object). Those tests pass BEFORE and AFTER
the change, which is the evidence.

Whole-program output is byte-identical (empty scope = all methods)."
```

---

## Task 4: E2E and docs

**Files:**
- Create: `test-fixtures/tests/test_buildcg_rooted.sh`
- Modify: `docs/tools/buildcg.md`
- Modify: `docs/tools/cfg-index.md` (cross-reference)

- [ ] **Step 1: Write the E2E test**

Create `test-fixtures/tests/test_buildcg_rooted.sh` (`chmod +x`). Tests are auto-discovered by glob.

```bash
#!/usr/bin/env bash
# Test: buildcg --from seeds CHA from a single root, and the artifact is self-describing.
#
# A root-seeded callgraph.json has the SAME schema as a whole-program one but answers FEWER
# questions. Fed a query it cannot answer it would return well-formed, plausible, SILENTLY
# TRUNCATED output -- the trap that got the optional --call-graph fallback deleted. It must
# fail LOUDLY instead, and this test asserts the failure, not merely "no crash".
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "buildcg: root-seeded CHA"

ROOT_CLS="com.example.app.OrderService"
ROOT_METHOD="processOrder"

$B buildcg --from "$ROOT_CLS" --from-method "$ROOT_METHOD" --output "$OUT/rooted-cg.json"

assert_json_contains "$OUT/rooted-cg.json" \
    '.seededFrom | length == 1' \
    "rooted buildcg records its seed root in seededFrom"

assert_json_contains "$OUT/rooted-cg.json" \
    '.seededFrom[0] | contains("processOrder")' \
    "seededFrom names the actual root"

assert_json_contains "$OUT/callgraph.json" \
    'has("seededFrom") | not' \
    "whole-program buildcg has NO seededFrom (absent = whole-program)"

ROOTED=$(jq '.callees | length' "$OUT/rooted-cg.json")
WHOLE=$(jq '.callees | length' "$OUT/callgraph.json")
if [ "$ROOTED" -lt "$WHOLE" ] && [ "$ROOTED" -gt 0 ]; then
    pass "rooted graph is a strict, non-empty subset ($ROOTED of $WHOLE callers)"
else
    fail "rooted graph is not a strict non-empty subset" "rooted=$ROOTED whole=$WHOLE"
fi

# every caller in the rooted graph has a line range (the body-scan restriction must not drop one)
if jq -e '[.callees | keys[]] - [.methodLines | keys[]] | length == 0' "$OUT/rooted-cg.json" >/dev/null; then
    pass "every caller in the rooted graph has a methodLines entry"
else
    fail "the body-scan restriction dropped a method that is IN the graph" \
        "$(jq -c '[.callees | keys[]] - [.methodLines | keys[]]' "$OUT/rooted-cg.json")"
fi

# cfg-index accepts the seeded graph for ITS OWN root
$B cfg-index --call-graph "$OUT/rooted-cg.json" \
    --from "$ROOT_CLS" --from-method "$ROOT_METHOD" \
    --cfg-output "$OUT/rooted-idx.json" 2>/dev/null
assert_json_contains "$OUT/rooted-idx.json" \
    '.refIndex | length > 0' \
    "cfg-index accepts a seeded graph for its own root"

# ...and REFUSES a different root. Loudly -- not with an empty index.
if $B cfg-index --call-graph "$OUT/rooted-cg.json" \
        --from com.example.app.ExceptionService --from-method handleException \
        --cfg-output "$OUT/should-not-exist.json" >/dev/null 2>"$OUT/guard-err.txt"; then
    fail "cfg-index ACCEPTED a seeded graph for a root it was not seeded from" \
        "it must refuse loudly; a truncated index is indistinguishable from a correct one"
else
    if grep -q "root-seeded" "$OUT/guard-err.txt"; then
        pass "cfg-index refuses a seeded graph for a different root, and says why"
    else
        fail "cfg-index failed, but not with the seeded-graph error" "$(head -3 "$OUT/guard-err.txt")"
    fi
fi

report
```

- [ ] **Step 2: Run it, verify it passes**

Run: `bash test-fixtures/tests/test_buildcg_rooted.sh`
Expected: 7/7 passed.

- [ ] **Step 3: Document in `docs/tools/buildcg.md`**

Add `--from` / `--from-method` / `--from-line` to the Options table, add `seededFrom` to the Output
Schema section, and add this section before `## Notes`:

```markdown
## Rooted mode (root-seeded CHA)

With `--from`, buildcg seeds CHA from a single root instead of every non-abstract project method.
CHA's cost tracks the **reachable set**, not the seed count, so this is dramatically cheaper — and
the forward call tree is **identical** to whole-program (verified on jdtcore across 4 roots,
4 → 70,162 edges: 0 missing, 0 extra).

| root | reachable edges | whole-program CHA | root-seeded CHA |
|---|---|---|---|
| `ProblemReporter.computeSeverity` | 4 | 16,188 ms | **1 ms** |
| `Main.configure` | 308 | 16,299 ms | **4 ms** |
| `Main.main` | 70,162 | 16,687 ms | **1,414 ms** |

```bash
bytecode --prefix com.example. build/classes buildcg \
    --from com.example.OrderService --from-method processOrder \
    --output rooted-cg.json

bytecode --prefix com.example. build/classes cfg-index \
    --call-graph rooted-cg.json \
    --from com.example.OrderService --from-method processOrder \
    --cfg-output rooted.json
```

Loading the classpath is still required (~0.5 s): virtual dispatch resolution is only sound with a
complete type hierarchy. Seeding CHA from *all methods* is what is unnecessary.

### `seededFrom` — and what a rooted graph CANNOT do

A rooted `callgraph.json` carries `"seededFrom": ["<sig>"]`. **An absent key means whole-program**,
so every existing call graph stays valid.

A root-seeded graph holds only what its seed root reaches. It has the same schema as a whole-program
graph, so a consumer given the wrong question would return well-formed, plausible, **silently
truncated** output. Consumers therefore **refuse**:

- **`cfg-index --from Y`** against a graph seeded from X → error naming both roots.
- **`calltree --to`** (backward queries) → error. They need a whole-program graph, and no
  approximation is offered.

The rule is that your root must appear **verbatim in `seededFrom`** — not merely be *reachable* in
the graph. A method CHA explored but which has no callees is absent from `callees`, and so is a
method CHA never explored: the two are indistinguishable in the output, so a reachability check
would silently pass the second case. This is cheap to obey, because a rooted rebuild costs ~1 s.
```

- [ ] **Step 4: Run every suite**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test
cd python && uv run pytest -q --ignore=mutants
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```
Expected: all pass, E2E now **28/28**.

- [ ] **Step 5: Commit**

```bash
git diff --cached --name-only    # READ THIS
git add test-fixtures/ docs/
git commit -m "test(e2e): buildcg rooted mode; document --from and seededFrom

E2E asserts the guard FIRES -- that cfg-index refuses a seeded graph for a root it was not
seeded from, loudly, with an error naming both roots. It asserts the failure, not merely
'no crash': a truncated-but-well-formed index is indistinguishable from a correct one, so
'it didn't error' would be a gate that cannot fail."
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `buildcg --from/--from-method/--from-line` | 2 |
| Shared `RootOptions` mixin (one impl, not two) | 2 |
| CHA seeded from `List.of(root)` | 2 |
| `seededFrom` in schema; absent = whole-program | 1 (read) + 2 (write) |
| Guard: root must be verbatim in `seededFrom` | 1 |
| Guard: backward queries refused | 1 |
| Guards in BOTH readers (Java + Python) | 1 |
| Bridge detection stays whole-program | 3 |
| Body building restricted to reachable set | 3 |
| Tests documenting the bridge non-risk | 3 |
| Soundness: rooted == whole-program restricted | 2 |
| Determinism | 2 |
| Perf ≤ 2 s on jdtcore | 2, 3 |

No gaps.

**Type consistency:** `buildCallGraph(String rootSig)` (`""` = whole-program), `CallGraphResult
.seededFrom()` → `List<String>`, `ForwardTracer.CallGraphMaps.seededFrom()` → `List<String>`,
`RootOptions.isRooted()/validate()/resolve(tracer)`, Python `seeded_from(cg_data) -> list[str]` and
`assert_can_answer(cg_data, root_sig) -> None`. Consistent across all tasks.

**Ordering:** guards (1) precede the producer (2), so no commit can leave a rooted graph
undetectable. Task 3 is separable — Task 2 alone is correct, just ~1.4 s slower.
