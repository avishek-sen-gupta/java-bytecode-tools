# The Call Site as the Model's Unit — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the **call site** the unit of the model instead of the (caller, callee) pair, so a method calling the same callee twice yields two children with two correct lines — and delete the string-matching heuristic that currently guesses those lines.

**Architecture:** `buildcg` already walks `CallGraph.callsFrom()`, which hands back `(resolvedTarget, invokeStmt)` pairs — it just discards the statement and `.distinct()`s the targets, then *separately* re-walks bodies to collect lines keyed by *declared* signature. That second walk is what created two incompatible key spaces and forced `findCallSiteLine`'s name-based join. We build both maps from the one `callsFrom()` walk, carry the line through on `CalleeEntry`, emit one child/ref-block/drilldown-edge per call site, and delete the guessing.

**Tech Stack:** Java 21, SootUp 2.0.0, Jackson, JUnit 5, Maven. Python 3.13 (consumers), pytest. Bash E2E.

**Spec:** `docs/superpowers/specs/2026-07-13-call-site-as-model-unit-design.md`

## Global Constraints

- **No static methods in Java.** Instance methods and dependency injection only.
- **`--call-graph` is required** for `cfg-index` (commit `33a95a7`). There is exactly **one** callee provider and **one** signature space. Do not reintroduce a bytecode-walk fallback.
- **`callees` stays project-filtered; `callsites` does not.** `callees` drives reachability (DFS) and must contain only project methods. `callsites` holds **every** call site including library targets — that is what restores `filtered` children (see Task 3).
- **`buildcg` must become deterministic** in this dimension: line lists are sorted (`TreeSet`), replacing today's `putIfAbsent` race inside a parallel stream.
- **Statements with `line <= 0`** (synthetic/bridge/compiler-generated; 1,142 on jdtcore) must still yield a **child** (reachability matters) but with `callSiteLine` omitted, **no ref block, and no drilldown edge**. Today the edge falls back to `firstBlockId(blocks)` — a fabricated location. Emit nothing rather than a lie.
- Formatter: `google-java-format` (Java), `black` (Python). An **all-tests pre-commit hook** runs the full Java + Python suite on every commit — expect commits to take minutes. Never bypass with `--no-verify`.

## Ground truth this must fix

Measured against SootUp's call graph on jdtcore, with today's code:

- **4,296 of 74,626 children (5.8%)** report a `callSiteLine` at which that call **does not happen**.
- **45,384 real call sites (~38%)** never appear in the output at all.

## File Structure

| File | Responsibility |
|------|----------------|
| `java/bytecode-analysis/.../CallGraphBuilder.java` | Build `callees` **and** `callsites` from one `callsFrom()` walk. `callsites` value becomes a sorted line list. Bridge collapsing merges line lists. |
| `java/bytecode-cli/.../output/CallGraphJsonWriter.java` | Serialise the new `callsites` shape. |
| `java/bytecode-analysis/.../DiscoveryResult.java` | `CalleeEntry` gains `callSiteLine`. |
| `java/bytecode-analysis/.../ForwardTracer.java` | Provider returns `List<CallSite>`; `buildMethodCFG` emits per call site; `resolveCallSiteLine` deleted. |
| `java/bytecode-analysis/.../StmtAnalyzer.java` | `findCallSiteLine` deleted. |
| `java/bytecode-analysis/.../RootedDiscovery.java` | Carry the line into `CalleeEntry`. |
| `ui/cfg_lookup.py` | Read a line **list** instead of a scalar. |
| `python/org/mojo/tools/cfg_root.py` | `--db` path stops de-duplicating call sites. |
| `docs/tools/buildcg.md`, `docs/tools/cfg-index.md` | New `callsites` schema; `children` may repeat a callee. |

---

### Task 1: `buildcg` records every call site, sorted, from one walk

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderCallSitesTest.java` (new)

**Interfaces:**
- Produces: `CallGraphResult(Map<String, List<String>> graph, Map<String, Map<String, List<Integer>>> callsites, Map<String, MethodLineRange> methodLines)` — note `callsites`' value type changes from `Map<String, Integer>` to `Map<String, List<Integer>>`.
- Produces (JSON): `"callsites": { "<caller>": { "<callee>": [10, 20] } }`

**Background the implementer needs:** `buildCallGraph` (around line 111) already does
`cg.callsFrom(sig).stream().map(call -> call.getTargetMethodSignature()...).distinct()`. The
`CallGraph.Call` object it is streaming **also** carries `call.getInvokableStmt()` — the actual invoke
statement, hence the line. It is thrown away. Meanwhile `scanBodyExtras` re-walks every body to build
`callsites` with the **declared** invoke signature, which is a *different* signature from the
CHA-resolved one (11 of 18 fixture callers disagree). That mismatch is the whole bug.

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderCallSitesTest.java`:

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

class CallGraphBuilderCallSitesTest {

  private static CallGraphBuilder.CallGraphResult result;

  @BeforeAll
  static void buildOnce() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BytecodeTracer tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
    result = new CallGraphBuilder(tracer).buildCallGraph();
  }

  @Test
  void everyCallsitesKeyIsAKnownCallee() {
    // THE property whose absence forced findCallSiteLine to do a name-based join.
    // `callsites` is NOT project-filtered (it holds library targets too), so the check is:
    // every PROJECT key of callsites[caller] must appear in callees[caller].
    for (var caller : result.callsites().entrySet()) {
      List<String> callees = result.graph().getOrDefault(caller.getKey(), List.of());
      for (String target : caller.getValue().keySet()) {
        if (!target.startsWith("<com.example.app.")) continue; // library target: not in `callees`
        assertTrue(
            callees.contains(target),
            "callsites key not present in callees: " + target + " (caller " + caller.getKey() + ")");
      }
    }
  }

  @Test
  void lineListsAreSortedAndNonEmpty() {
    for (var caller : result.callsites().entrySet()) {
      for (var e : caller.getValue().entrySet()) {
        List<Integer> lines = e.getValue();
        assertFalse(lines.isEmpty(), "empty line list for " + e.getKey());
        List<Integer> sorted = lines.stream().sorted().toList();
        assertEquals(sorted, lines, "line list must be sorted: " + e.getKey());
      }
    }
  }

  @Test
  void aCalleeCalledTwiceRecordsBothLines() {
    // NestedExceptionService.nestedHandle calls PrintStream.println at two distinct lines.
    String caller = "<com.example.app.NestedExceptionService: void nestedHandle(int)>";
    Map<String, List<Integer>> sites = result.callsites().get(caller);
    assertNotNull(sites, "fixture caller must have call sites: " + caller);
    List<Integer> printlnLines =
        sites.entrySet().stream()
            .filter(e -> e.getKey().contains("PrintStream") && e.getKey().contains("println"))
            .map(Map.Entry::getValue)
            .findFirst()
            .orElseThrow(() -> new AssertionError("no println call site recorded"));
    assertTrue(
        printlnLines.size() >= 2,
        "println is called from >1 line; both must be recorded, got " + printlnLines);
  }

  @Test
  void buildIsDeterministic() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BytecodeTracer t2 = new BytecodeTracer(cp, List.of("com.example.app"), null);
    CallGraphBuilder.CallGraphResult second = new CallGraphBuilder(t2).buildCallGraph();
    assertEquals(result.callsites(), second.callsites(), "callsites must be reproducible");
    assertEquals(result.graph(), second.graph(), "callees must be reproducible");
  }
}
```

> The real API is `new CallGraphBuilder(BytecodeTracer).buildCallGraph()` — that is what
> `BuildCgCommand` calls. Do not change it.

- [ ] **Step 2: Run it and see it fail**

```bash
cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderCallSitesTest -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: compile error (`callsites()` returns `Map<String, Integer>`, not `Map<String, List<Integer>>`).

- [ ] **Step 3: Change the record types**

In `CallGraphBuilder.java`:

```java
  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<Integer>>> callsites,
      Map<String, MethodLineRange> methodLines) {}
```

And `BodyExtras` no longer carries `callsites` — it keeps only `methodLines` and `bridgeSigs`.
(Read the record and update it; it currently has three components.)

- [ ] **Step 4: Build `callsites` in the SAME walk that builds `callees`**

In `buildCallGraph`, the stream currently discards the statement. Replace it so the one walk fills
both maps. Use a `TreeSet<Integer>` while accumulating (sorted, deduped), converted to `List` at the
end:

```java
    Map<String, Map<String, java.util.TreeSet<Integer>>> sites = new LinkedHashMap<>();
    Map<String, List<String>> graph = new LinkedHashMap<>();

    for (MethodSignature sig : cg.getMethodSignatures()) {
      if (!projectSigs.contains(sig.toString())) continue;
      String caller = sig.toString();
      List<String> callees = new ArrayList<>();
      for (CallGraph.Call call : cg.callsFrom(sig)) {
        String target = call.getTargetMethodSignature().toString();

        // `callees` is PROJECT-FILTERED -- it drives reachability.
        if (projectSigs.contains(target) && !callees.contains(target)) callees.add(target);

        // `callsites` is NOT filtered -- library targets belong here, and are what make
        // `filtered` children (and their lines) possible downstream.
        int line = stmtAnalyzer.stmtLine(call.getInvokableStmt());
        if (line <= 0) continue;
        sites.computeIfAbsent(caller, k -> new LinkedHashMap<>())
             .computeIfAbsent(target, k -> new java.util.TreeSet<>())
             .add(line);
      }
      if (!callees.isEmpty()) graph.put(caller, callees);
    }

    Map<String, Map<String, List<Integer>>> callsites = new LinkedHashMap<>();
    sites.forEach((caller, m) -> {
      Map<String, List<Integer>> inner = new LinkedHashMap<>();
      m.forEach((target, lines) -> inner.put(target, List.copyOf(lines)));
      callsites.put(caller, inner);
    });
```

This is **sequential**, not a parallel stream — which removes the `putIfAbsent` race that made the
recorded line nondeterministic. If the sequential walk proves too slow on a large corpus, parallelise
with a `ConcurrentHashMap` of `TreeSet` and synchronise the `TreeSet.add` — but measure first; do not
pre-optimise.

Delete the `callsites` accumulation from `scanBodyExtras`. It keeps `methodLines` and `bridgeSigs`.

- [ ] **Step 5: Update bridge collapsing to merge line LISTS**

`collapseCallsiteBridges` currently does `redirected.putIfAbsent(real, line)` on a scalar. It must
merge sets:

```java
  Map<String, Map<String, List<Integer>>> collapseCallsiteBridges(
      Map<String, Map<String, List<Integer>>> callsites,
      Set<String> bridgeSigs,
      Map<String, List<String>> rawGraph) {
    if (bridgeSigs.isEmpty()) return callsites;
    Map<String, Map<String, List<Integer>>> result = new LinkedHashMap<>();
    for (var outer : callsites.entrySet()) {
      String callerSig = outer.getKey();
      if (bridgeSigs.contains(callerSig)) continue;
      Map<String, java.util.TreeSet<Integer>> redirected = new LinkedHashMap<>();
      for (var inner : outer.getValue().entrySet()) {
        String calleeSig = inner.getKey();
        List<Integer> lines = inner.getValue();
        if (bridgeSigs.contains(calleeSig)) {
          for (String real : rawGraph.getOrDefault(calleeSig, List.of())) {
            if (!real.equals(calleeSig)) {
              redirected.computeIfAbsent(real, k -> new java.util.TreeSet<>()).addAll(lines);
            }
          }
        } else {
          redirected.computeIfAbsent(calleeSig, k -> new java.util.TreeSet<>()).addAll(lines);
        }
      }
      Map<String, List<Integer>> out = new LinkedHashMap<>();
      redirected.forEach((k, v) -> out.put(k, List.copyOf(v)));
      result.put(callerSig, out);
    }
    return result;
  }
```

- [ ] **Step 6: Update the JSON writer**

In `CallGraphJsonWriter.write`:

```java
    gen.writeObjectFieldStart("callsites");
    for (Map.Entry<String, Map<String, List<Integer>>> entry : result.callsites().entrySet()) {
      gen.writeObjectField(entry.getKey(), entry.getValue());
    }
    gen.writeEndObject();
```

- [ ] **Step 7: Run the tests**

```bash
cd java && mvn -pl bytecode-analysis -am test -Dtest=CallGraphBuilderCallSitesTest -Dsurefire.failIfNoSpecifiedTests=false
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: the 4 new tests pass. Two existing test files assert the old scalar `callsites` shape and
**will fail**:

- `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderTest.java`
- `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriterTest.java`

Update their expected values to the list shape. **This is the one place in the plan where you may
change an existing test's expectations**, because the schema is deliberately changing. Report exactly
what you changed, old value and new.

- [ ] **Step 7b: Keep the Python consumers working — this commit CANNOT land without it**

**Why this is in Task 1 and not Task 4.** An all-tests pre-commit hook runs the full Java **and
Python** suite on every commit. The moment `callsites`' value becomes a list, `calltree.py:87` does
`if callsite_line > 0` on a list and 8 E2E tests die with `TypeError`. So the schema change and a
Python that survives it are **one atomic commit**. (This plan originally split them across Tasks 1
and 4. That was wrong — those two facts cannot both hold.)

This step is *expand*, not *migrate*: **preserve today's behaviour exactly.** Normalise a list back
to the single line each consumer already expects (the first, i.e. lowest, since lists are sorted).
Task 4 replaces this shim with real per-call-site handling.

Add one shared helper. Put it in `python/org/mojo/tools/callsite_compat.py`:

```python
"""Transitional shim: read a callsites value that may be a scalar line or a line list.

buildcg's `callsites` value changed from a single line to a sorted list of every line at which
the caller invokes that callee. Consumers are migrated to use the whole list in a later step; until
then this preserves their existing single-line behaviour by taking the first (lowest) line.
"""


def first_line(value: int | list[int]) -> int:
    """The single call-site line a legacy consumer expects. 0 when unknown."""
    if isinstance(value, list):
        return value[0] if value else 0
    return value or 0
```

Apply it at every consumer that reads a `callsites` value:

- `python/org/mojo/tools/calltree.py` — lines ~85 and ~95:
  `callsite_line = first_line(callsites.get(caller_sig, {}).get(sig, 0)) if caller_sig else 0`
  Update the type hints on the `callsites` parameter (line ~63) to
  `dict[str, dict[str, int | list[int]]]`.
- `python/org/mojo/tools/j2ee/jspmap/jspmap.py` — the `callsites` parameter (line ~162) and the
  `cg_data.get("callsites", {})` read (line ~270). Apply `first_line` wherever a value is used as a
  number; widen the type hints the same way.
- `ui/cfg_lookup.py` — `load_callgraph_index` unpacks `for callee_sig, line in callee_lines.items()`.
  Change to `for callee_sig, v in callee_lines.items()` and `line = first_line(v)`. **Do not** expand
  to one entry per line here — that is Task 4's job, and doing it now would change cfg-ui's behaviour
  in a commit that is supposed to be behaviour-preserving.
- `python/org/mojo/tools/db_index/calltree_loader.py` — `load_callsites` reads the **DuckDB**, not the
  JSON, so it still returns scalars. It feeds the same `calltree.py` function. Leave it returning
  scalars: `first_line` accepts both, so the two sources stay compatible. Do not change it.

Run the Python suites:

```bash
cd python && uv run pytest -q --ignore=mutants
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```

All three must be green. **Behaviour must be unchanged** — the E2E suite is the proof.

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java \
        java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderCallSitesTest.java \
        python/org/mojo/tools/callsite_compat.py
git add -u java python ui
git commit -m "feat(buildcg): record every call site with its line, from one callsFrom() walk

callees and callsites were built from two different walks: callees from
CallGraph.callsFrom() (CHA-resolved signatures), callsites from a separate body
scan (declared invoke signatures). The two key spaces disagreed for 11 of 18
fixture callers, which is why findCallSiteLine had to join them by method NAME.

Both maps now come from the one callsFrom() walk, which already pairs the
resolved target with its invoke statement. callsites' value becomes a sorted
line LIST, so a callee called from two lines records both -- and the sort
replaces a putIfAbsent race inside a parallel stream that made the recorded
line nondeterministic."
```

---

> **AMENDED MID-EXECUTION — Tasks 2 and 3 are MERGED, and they absorb `cfg_root --db` from Task 4.**
>
> Task 2 originally claimed to be "pure plumbing, output unchanged". That is impossible.
> `buildMethodCFG` iterates `discovery.calleeMap()`, so the moment the provider returns one
> `CallSite` per call site, the calleeMap's **cardinality** changes and duplicate children appear
> immediately — in Task 2, not Task 3. The cardinality change **is** the fix; splitting it from the
> line it carries was artificial.
>
> And it reaches further: `test_cfg_root_db_equivalence.py` compares the JSON refIndex against the
> DuckDB one. Java will now emit one child per call site, but `cfg_root --db` still dedups them with
> a `seen` set — so the two diverge until that dedup is removed. That removal was in Task 4.
>
> Because an all-tests pre-commit hook gates every commit on the **whole** suite, task boundaries in
> this repo must fall on *suite-green* boundaries, not *logical-unit* boundaries. The atomic unit is:
>
> 1. `CalleeEntry` carries the line (below)
> 2. `buildMethodCFG` emits one child / ref block / drilldown edge per call site (Task 3 below)
> 3. `findCallSiteLine` + `resolveCallSiteLine` deleted (Task 3 below)
> 4. `cfg_root --db` stops de-duplicating (from Task 4)
> 5. the two tests that pin the old cardinality are updated:
>    - `test-fixtures/tests/test_ftrace_inter_slice.sh:48` asserts `.trace.children | length == 1`;
>      it becomes 2, because `ComplexService.entryMethod` calls `handleException` **twice** — which is
>      precisely the bug being fixed. Updating it is correct, not a weakening.
>    - `python/tests/test_cfg_root_db_equivalence.py` re-converges once (4) lands.
>
> Task 4 keeps only: `ui/cfg_lookup.py` (one index entry per line), docs, and the new E2E gate.

### Task 2: `CalleeEntry` carries the call-site line

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DiscoveryResult.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/RootedDiscoveryTest.java` (existing — update)

**Interfaces:**
- Consumes: the new `callsites: {caller: {callee: [lines]}}` from Task 1.
- Produces:
  - `public record CalleeEntry(String signature, Classification classification, int callSiteLine)`
  - `public record CallSite(String signature, int line)` — new, in `ForwardTracer`
  - `public Function<String, List<CallSite>> buildCalleeProvider() throws IOException` — return type changes from `List<String>`
  - `RootedDiscovery(CalleeClassifier, Function<String, List<CallSite>>)` — constructor param type changes
  - `Discovered discoverFrom(String rootSig, SootMethod rootMethod)` — unchanged

- [ ] **Step 1: Write the failing test**

Add to `RootedDiscoveryTest.java` (it already has `classifier()`, `method(sig)`, and a
`providerOf(Map)` helper — you must change `providerOf` to build `CallSite`s):

```java
  /** A callee provider backed by fixed (signature, line) pairs. */
  private java.util.function.Function<String, List<ForwardTracer.CallSite>> siteProviderOf(
      Map<String, List<ForwardTracer.CallSite>> edges) {
    return sig -> edges.getOrDefault(sig, List.of());
  }

  @Test
  void aCalleeCalledFromTwoLinesYieldsTwoEntries() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            siteProviderOf(
                Map.of(
                    CONTROLLER,
                    List.of(
                        new ForwardTracer.CallSite(SERVICE, 10),
                        new ForwardTracer.CallSite(SERVICE, 20)))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    List<DiscoveryResult.CalleeEntry> entries = found.discovery().calleeMap().get(CONTROLLER);
    assertEquals(2, entries.size(), "two call sites must yield two entries");
    assertEquals(List.of(10, 20), entries.stream().map(DiscoveryResult.CalleeEntry::callSiteLine).toList());
    // ...but the method itself is discovered ONCE
    assertEquals(java.util.Set.of(CONTROLLER, SERVICE), found.discovery().normalMethods());
    assertEquals(1, found.sigToMethod().keySet().stream().filter(SERVICE::equals).count());
  }

  @Test
  void calleeEntryCarriesTheLine() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            siteProviderOf(Map.of(CONTROLLER, List.of(new ForwardTracer.CallSite(SERVICE, 42)))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL, 42)),
        found.discovery().calleeMap().get(CONTROLLER));
  }
```

Then update every existing test in that file that builds a provider or asserts on a `CalleeEntry`, to
use the 3-arg `CalleeEntry` and `CallSite`-based provider. The existing tests
(`reachableCalleeIsDiscoveredAndClassifiedNormal`, `outOfProjectCalleeIsFilteredAndNotFollowed`,
`selfRecursionTerminatesAndAppearsOnce`, `mutualRecursionTerminatesWithBothAsNormal`,
`neverEmitsCycleClassification`, `everyNormalCalleeIsAKeyInTheResult`, the diamond test) must all keep
passing — their *behaviour* is unchanged, only the provider's type.

- [ ] **Step 2: Run it and see it fail**

```bash
cd java && mvn -pl bytecode-analysis -am test -Dtest=RootedDiscoveryTest -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: compile error — `CallSite` does not exist; `CalleeEntry` takes 2 args.

- [ ] **Step 3: Add the line to `CalleeEntry`**

In `DiscoveryResult.java`:

```java
  /** A single callee at a specific call site, with its classification and source line. */
  public record CalleeEntry(String signature, Classification classification, int callSiteLine) {}
```

- [ ] **Step 4: Add `CallSite` and change the provider**

In `ForwardTracer.java`:

```java
  /** One invoke: the resolved callee, and the source line it is called from (0 if unknown). */
  public record CallSite(String signature, int line) {}
```

Rewrite `buildCalleeProvider` to read the **`callsites`** map, not `callees`:

```java
  /**
   * One CallSite per invoke, read from the call graph's `callsites` map.
   *
   * <p>Reads `callsites`, NOT `callees`. `callees` is project-filtered, so building from it would
   * drop every library call -- and those must still appear as `filtered` children. `callsites` holds
   * every target, project or not, each with its line list.
   *
   * <p>A callee present in `callees` but absent from `callsites` was only ever called from a
   * statement with no line info; it still yields one CallSite, with line 0.
   */
  public Function<String, List<CallSite>> buildCalleeProvider() throws IOException {
    CallGraphMaps maps = loadCallGraphMaps();
    return sig -> {
      List<CallSite> out = new ArrayList<>();
      Map<String, List<Integer>> sites = maps.callsites().getOrDefault(sig, Map.of());
      sites.forEach((target, lines) -> lines.forEach(l -> out.add(new CallSite(target, l))));
      // callees with no recorded line (line <= 0 statements) still need a child
      for (String callee : maps.callees().getOrDefault(sig, List.of())) {
        if (!sites.containsKey(callee)) out.add(new CallSite(callee, 0));
      }
      return out;
    };
  }
```

You will need to widen `loadForwardCallGraph` (which today returns only the `callees` map) into
something returning both maps. Add:

```java
  /** Both maps from callgraph.json. */
  record CallGraphMaps(
      Map<String, List<String>> callees, Map<String, Map<String, List<Integer>>> callsites) {}

  CallGraphMaps loadCallGraphMaps() throws IOException {
    Path cache = tracer.getCallGraphCache();
    if (cache == null || !Files.exists(cache)) {
      throw new RuntimeException("Call graph not found. Run `buildcg` first.");
    }
    log.info("Loading call graph from {}...", cache);
    ObjectMapper m = new ObjectMapper();
    JsonNode root = m.readTree(cache.toFile());
    Map<String, List<String>> callees =
        m.convertValue(root.get("callees"), new TypeReference<>() {});
    Map<String, Map<String, List<Integer>>> callsites =
        m.convertValue(root.get("callsites"), new TypeReference<>() {});
    log.info("Loaded {} callers, {} with call sites", callees.size(), callsites.size());
    return new CallGraphMaps(callees, callsites);
  }
```

Keep `loadForwardCallGraph` only if another caller needs it; otherwise delete it.

- [ ] **Step 5: Carry the line through `RootedDiscovery`**

The DFS loop currently builds `new DiscoveryResult.CalleeEntry(calleeSig, classification)`. It now
iterates `CallSite`s:

```java
      List<DiscoveryResult.CalleeEntry> entries = new ArrayList<>();
      for (CallSite site : calleeProvider.apply(sig)) {
        Optional<SootMethod> callee = classifier.resolve(site.signature());
        entries.add(
            new DiscoveryResult.CalleeEntry(
                site.signature(),
                callee.isPresent() ? Classification.NORMAL : Classification.FILTERED,
                site.line()));
        if (callee.isPresent() && !visited.contains(site.signature())) {
          sigToMethod.put(site.signature(), callee.get());
          stack.push(site.signature());
        }
      }
```

Note the invariant is preserved: a callee reached from **two** call sites yields **two** entries but
is pushed and discovered **once** (`visited` guards it).

Change the constructor's parameter type to `Function<String, List<CallSite>>`.

- [ ] **Step 6: Carry the line through the whole-program path**

`ForwardTracer.writeCfgIndex` builds its `calleeMap` from `calleeProvider.apply(sig)`. It must now
produce one `CalleeEntry` per `CallSite`:

```java
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap =
        sigToMethod.keySet().stream()
            .collect(
                Collectors.toMap(
                    sig -> sig,
                    sig ->
                        calleeProvider.apply(sig).stream()
                            .map(
                                site ->
                                    new DiscoveryResult.CalleeEntry(
                                        site.signature(),
                                        knownSignatures.contains(site.signature())
                                            ? Classification.NORMAL
                                            : Classification.FILTERED,
                                        site.line()))
                            .toList(),
                    (a, b) -> a,
                    LinkedHashMap::new));
```

- [ ] **Step 7: Run the tests**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: PASS. `buildMethodCFG` still calls `resolveCallSiteLine` and ignores
`entry.callSiteLine()` — that is Task 3. The output is therefore unchanged so far, which is the point:
this task is purely plumbing.

- [ ] **Step 8: Commit**

```bash
git add -u java
git commit -m "feat(cfg-index): carry the call-site line on CalleeEntry

The callee provider now returns one CallSite (signature, line) per invoke rather
than a deduped list of signatures, and CalleeEntry carries the line.

The provider reads `callsites`, not `callees`: `callees` is project-filtered, so
building from it drops every library call -- and those must still appear as
`filtered` children. `callsites` holds every target with its line list.

A callee reached from two call sites now yields two CalleeEntries, but is still
discovered once. buildMethodCFG does not use the line yet."
```

---

### Task 3: One child, ref block and drilldown edge **per call site** — and delete the guessing

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java` (`buildMethodCFG`; delete `resolveCallSiteLine`)
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/StmtAnalyzer.java` (delete `findCallSiteLine`)
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java` (add)

**Interfaces:**
- Consumes: `CalleeEntry.callSiteLine()` from Task 2.
- Produces: `children[]` may contain the same `methodSignature` more than once, each with its own `callSiteLine`. Field **types are unchanged**.

- [ ] **Step 1: Write the failing test**

Append to `CfgIndexCommandIntegrationTest` (it already has `runCfgIndex(Path out, String... extra)`,
which passes `--call-graph`, and `refIndexOf(Path)`):

```java
  @Test
  void aCalleeCalledFromTwoLinesYieldsTwoChildren() throws Exception {
    Path out = outputDir.resolve("twosites.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);

    // NestedExceptionService.nestedHandle calls PrintStream.println from two distinct lines.
    String caller = "<com.example.app.NestedExceptionService: void nestedHandle(int)>";
    Map<String, Object> m = idx.get(caller);
    assertNotNull(m, "fixture method must be indexed: " + caller);

    @SuppressWarnings("unchecked")
    List<Map<String, Object>> children = (List<Map<String, Object>>) m.get("children");
    List<Map<String, Object>> println =
        children.stream()
            .filter(c -> String.valueOf(c.get("methodSignature")).contains("println"))
            .toList();

    assertEquals(2, println.size(), "two call sites must yield two children, got: " + println);
    List<Object> lines = println.stream().map(c -> c.get("callSiteLine")).toList();
    assertEquals(2, new java.util.HashSet<>(lines).size(), "the two children must have DIFFERENT lines: " + lines);
  }

  @Test
  void everyCallSiteLineIsRealAndDrilldownEdgesMatch() throws Exception {
    Path out = outputDir.resolve("lines.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);

    for (var e : idx.entrySet()) {
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> children =
          (List<Map<String, Object>>) e.getValue().getOrDefault("children", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> blocks =
          (List<Map<String, Object>>) e.getValue().getOrDefault("blocks", List.of());

      // every line a child claims must actually be a line of this method's body
      java.util.Set<Object> bodyLines = new java.util.HashSet<>();
      for (Map<String, Object> b : blocks) {
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> stmts =
            (List<Map<String, Object>>) b.getOrDefault("stmts", List.of());
        stmts.forEach(s -> bodyLines.add(s.get("line")));
      }
      for (Map<String, Object> c : children) {
        Object line = c.get("callSiteLine");
        if (line == null) continue; // line-less call site: allowed, but must have no drilldown edge
        assertTrue(
            bodyLines.contains(line),
            "callSiteLine " + line + " is not a line of " + e.getKey());
      }
    }
  }

  @Test
  void aLinelessCallSiteHasNoDrilldownEdge() throws Exception {
    Path out = outputDir.resolve("noline.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);

    for (var e : idx.entrySet()) {
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> children =
          (List<Map<String, Object>>) e.getValue().getOrDefault("children", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> edges =
          (List<Map<String, Object>>) e.getValue().getOrDefault("edges", List.of());
      long drilldowns = edges.stream().filter(x -> "drilldown".equals(x.get("kind"))).count();
      long withLine = children.stream().filter(c -> c.get("callSiteLine") != null).count();
      assertEquals(
          withLine, drilldowns,
          "one drilldown edge per child WITH a line, and none for line-less ones: " + e.getKey());
    }
  }
```

- [ ] **Step 2: Run and see it fail**

```bash
cd java && mvn -pl bytecode-cli -am test -Dtest=CfgIndexCommandIntegrationTest -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: `aCalleeCalledFromTwoLinesYieldsTwoChildren` FAILS with 1 child, not 2.

- [ ] **Step 3: Rewrite the child/ref-block/edge loop**

In `ForwardTracer.buildMethodCFG`, replace the loop. Note the ref-block counter is now **separate**
from the child index, because a line-less call site yields a child but **no** ref block:

```java
    List<DiscoveryResult.CalleeEntry> callSites = discovery.calleeMap().getOrDefault(sig, List.of());
    List<CfgChild> children = new ArrayList<>();
    int refCount = 0;
    for (DiscoveryResult.CalleeEntry entry : callSites) {
      int csLine = entry.callSiteLine();
      children.add(buildChildNode(entry.signature(), entry.classification(), csLine));

      // A call site with no line info (synthetic/bridge/compiler-generated) gets a child -- it is
      // really called -- but no ref block and no drilldown edge: we do not know where to hang them,
      // and the old code hung them off the first block, which was a fabricated location.
      if (csLine <= 0) continue;

      String refBlockId = "R" + refCount++;
      blocks.add(
          new RefBlock(
              refBlockId,
              entry.signature(),
              extractClassName(entry.signature()),
              extractMethodName(entry.signature()),
              List.of()));

      String srcBlock = findBlockForLine(blocks, csLine);
      if (srcBlock.isEmpty()) continue; // line not in any block: no honest source for the edge
      edges.add(new CfgEdge(srcBlock, refBlockId, null, "drilldown", null));
    }
```

- [ ] **Step 4: Delete the guessing**

Delete `resolveCallSiteLine` from `ForwardTracer` and `findCallSiteLine` from `StmtAnalyzer`. Nothing
calls them now. If a test calls `findCallSiteLine`, delete that test — it was testing a heuristic that
no longer exists. Say which in your report.

- [ ] **Step 5: Run the tests**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: PASS. **Some existing tests will now see more children than before** (that is the fix). Do
NOT weaken an assertion to accommodate it without understanding — if a test asserted "exactly N
children", the new N may legitimately be larger. Report each one you touch, with the old and new
count.

- [ ] **Step 6: Commit**

```bash
git add -u java
git commit -m "fix(cfg-index): emit one child, ref block and drilldown edge PER CALL SITE

buildMethodCFG iterated callees, not call sites, so a method calling foo() twice
emitted one child at one line. Measured on jdtcore: 45,384 real call sites -- ~38%
of them -- never appeared in the output at all, and 4,296 of 74,626 children
(5.8%) reported a callSiteLine at which that call does not happen.

The line now comes from CalleeEntry, recorded where the invoke was resolved.
findCallSiteLine and resolveCallSiteLine are deleted: they existed only to guess
the line back by string-matching a callee signature against sourceTrace, with an
endsWith() fallback that matched ANY receiver of the same method name.

A call site with no line info yields a child but no ref block and no drilldown
edge -- the old code hung the edge off the first block, a fabricated location."
```

---

### Task 4: Python consumers, docs, and end-to-end proof

**Files:**
- Modify: `ui/cfg_lookup.py` (`load_callgraph_index`)
- Modify: `python/org/mojo/tools/cfg_root.py` (the `--db` path's de-duplication)
- Modify: `docs/tools/buildcg.md`, `docs/tools/cfg-index.md`
- Test: `ui/tests/test_cfg_lookup.py` (or the existing cfg-ui test file), `test-fixtures/tests/test_cfg_index_callsites.sh` (new)

**Interfaces:**
- Consumes: `callsites: {caller: {callee: [lines]}}` (Task 1); `children[]` with repeats (Task 3).

- [ ] **Step 1: Fix `ui/cfg_lookup.py`**

`load_callgraph_index` currently reads a scalar line. It builds a `(caller_class, caller_method, line)
-> [callees]` index — i.e. it is *already* asking "what is called at line N?", and the scalar is
exactly why a second call to the same callee had no hyperlink.

```python
def load_callgraph_index(path: Path) -> dict[tuple[str, str, int], list[tuple[str, str]]]:
    """Build (caller_class, caller_method, line) → [(callee_class, callee_method)] index."""
    callsites = json.loads(path.read_text()).get("callsites", {})
    pairs = sorted(
        [
            ((caller_cls, caller_method, line), parse_sig(callee_sig))
            for caller_sig, callee_lines in callsites.items()
            for callee_sig, lines in callee_lines.items()
            for line in lines
            for caller_cls, caller_method in (parse_sig(caller_sig),)
        ],
        key=lambda p: p[0],
    )
    return {
        key: [callee for _, callee in group]
        for key, group in _groupby(pairs, key=lambda p: p[0])
    }
```

- [ ] **Step 2: Stop `cfg_root --db` from discarding call sites**

In `cfg_root.py`, the `--db` path's callee query is documented as *"Return unique in-scope callees in
first-invocation-ordinal order"* and uses a `seen: set[str]` to dedupe. The `invocation` table is
already keyed `(stmt_id, target_sig)` — one row per call site. Remove the `seen` set so every row
becomes a child. Keep the CHA fallback (`_resolve_interface_impls`) exactly as it is.

The function is `_callees_ordered(con, sig, known_sigs)` at `python/org/mojo/tools/cfg_root.py:277`.
Do not change its signature — only stop it de-duplicating. Its docstring currently says *"Return
unique in-scope callees…"*; update that too.

- [ ] **Step 3: Run the Python suites**

```bash
cd python && uv run pytest -q --ignore=mutants
cd ui && uv run pytest -q
```

Expected: PASS. If a cfg-ui test asserts the old scalar shape, update it — the schema changed.

- [ ] **Step 4: Write the end-to-end test**

Create `test-fixtures/tests/test_cfg_index_callsites.sh` (make it executable). `lib-test.sh` defines
`B` (the CLI, already carrying `--prefix com.example.` and the classpath), `UV`, `OUT` (already
holding `callgraph.json` and `cfg-index.json`), and `pass`/`fail`/`assert_json_contains`/`report`.

```bash
#!/usr/bin/env bash
# Test: the call site is the unit -- a callee called twice yields two children,
# each with its own real line, and every callSiteLine is a real line of the caller.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "cfg-index: the call site is the model's unit"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(type == "array")] | length > 0' \
    "callsites values are line LISTS, not scalars"

assert_json_contains "$OUT/callgraph.json" \
    '[.callsites[] | .[] | select(length > 1)] | length > 0' \
    "at least one callee is recorded at more than one line"

# NestedExceptionService.nestedHandle calls println at two distinct lines
CALLER='<com.example.app.NestedExceptionService: void nestedHandle(int)>'
N=$(jq --arg c "$CALLER" \
    '[.refIndex[$c].children[] | select(.methodSignature | contains("println"))] | length' \
    "$OUT/cfg-index.json")
if [ "$N" -ge 2 ]; then
    pass "a callee called from two lines yields two children ($N)"
else
    fail "call sites are still collapsed" "expected >= 2 println children, got $N"
fi

# every callSiteLine must be a real line of its caller's body
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        . as $e
        | ([$e.value.blocks[].stmts[].line] | unique) as $lines
        | [$e.value.children[]? | select(.callSiteLine != null) | .callSiteLine]
          | all(. as $l | $lines | index($l) != null))' \
    "every callSiteLine is a real line of the caller"

# one drilldown edge per child that has a line
assert_json_contains "$OUT/cfg-index.json" \
    '.refIndex | to_entries | all(
        ([.value.children[]? | select(.callSiteLine != null)] | length) as $withline
        | ([.value.edges[]? | select(.kind == "drilldown")] | length) as $dd
        | $withline == $dd)' \
    "one drilldown edge per child with a line, none for line-less ones"

report
```

```bash
chmod +x test-fixtures/tests/test_cfg_index_callsites.sh
./test-fixtures/tests/test_cfg_index_callsites.sh
./test-fixtures/run-e2e.sh
```

Expected: the new test passes; the full E2E suite (24 cases now) passes.

- [ ] **Step 5: Update the docs**

In `docs/tools/buildcg.md`, change the `callsites` schema description to the list shape:

```json
"callsites": { "<caller sig>": { "<callee sig>": [10, 20] } }
```

State that the value is a **sorted list of every source line at which the caller invokes that
callee**, keyed by the CHA-resolved target (the same key space as `callees`), and that `callsites` —
unlike `callees` — is **not** project-filtered, so it also carries library targets.

In `docs/tools/cfg-index.md`, under the output schema, state that `children[]` contains **one entry
per call site**, so the same `methodSignature` may appear more than once with different
`callSiteLine`s, and that a call site with no line info has no `callSiteLine` and contributes no
`drilldown` edge.

- [ ] **Step 6: Commit**

```bash
git add ui/cfg_lookup.py python/org/mojo/tools/cfg_root.py \
        test-fixtures/tests/test_cfg_index_callsites.sh \
        docs/tools/buildcg.md docs/tools/cfg-index.md
git add -u ui python
git commit -m "feat: consume per-call-site data in cfg-ui and cfg-root; document the schema

cfg_lookup's index is keyed (caller, method, line) -- it was already asking 'what
is called at line N?' -- so a scalar line meant a second call to the same callee
had no hyperlink. It now reads the line list.

cfg_root's --db path deduped call sites away with a `seen` set to match the lossy
JSON, even though the invocation table is already keyed (stmt_id, target_sig).
It now emits one child per row."
```

---

## Verification

```bash
cd java && mvn -q test                     # full Java suite
cd python && uv run pytest -q --ignore=mutants
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh                 # full E2E

# Ground truth on a real corpus: no false lines, no dropped call sites.
JAR=~/.m2/repository/eclipse/jdtcore/3.1.0/jdtcore-3.1.0.jar
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/cg.json
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" cfg-index --call-graph /tmp/cg.json \
    --cfg-output /tmp/idx.json

# Before this change: 4,296 of 74,626 children (5.8%) reported a line at which the
# call does not happen, and 45,384 real call sites were absent. Both must now be 0.
# Also: buildcg must be byte-identical across two fresh runs.
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/cg2.json
cmp /tmp/cg.json /tmp/cg2.json && echo "buildcg deterministic"
```
