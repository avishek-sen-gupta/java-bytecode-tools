# A Call Site Is an Invoke Statement — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Identify a call site by its **invoke statement**, not by `(callee, line)` — recovering 7,906 collapsed call sites and giving every drilldown edge its exact source block.

**Architecture:** `StatementIdIndex` already assigns a stable `<sig>#sN` to every statement, and the DuckDB path already keys its `invocation` table on it. `buildcg` maps each `CallGraph.Call.getInvokableStmt()` through that index and records it; `cfg-index` takes the block straight from the id instead of searching by line. `findBlockForLine` is deleted.

**Tech Stack:** Java 21, SootUp 2.0.0, Jackson, JUnit 5, Maven. Python 3.13, pytest. Bash E2E.

**Spec:** `docs/superpowers/specs/2026-07-13-call-site-identity-is-the-statement-design.md`
**Closes:** `java-bytecode-tools-68t`, `java-bytecode-tools-rmy`

## Global Constraints

- **ONE COMMIT.** An all-tests pre-commit hook gates every commit on the **full Java + Python + E2E** suite. `callsites` is a breaking schema change read by `calltree.py`, `jspmap.py`, `cfg_lookup.py`, `callsite_compat.py`, plus the Java writer/reader. They cannot be split. This has been learned the hard way twice on this codebase — do not attempt to stage it.
- **NEVER bypass the hook with `--no-verify`.** If it fails, that is a real signal.
- **A statement with no block has no id.** `StatementIdIndex` walks `getBlocksSorted()`; statements in unreachable code (8 on jdtcore) are in `getStmts()` but no block. `"has no stmtId"` and `"is unreachable"` are the same fact. Such a call site yields a **child with a line**, but **no `stmtId`, no ref block, no drilldown edge** — exactly as today. Do not "fix" this into a throw: a previous attempt did, and cfg-index died on a real corpus.
- The invariant remains **`drilldown edges <= children with a line`**, never `==`.
- No static methods in Java (`StatementIdIndex.create` is pre-existing and static — use it, do not add more). Python: black, functional style, no `None` checks, no `Optional` in type hints, constants not magic strings.
- Do NOT change reachability semantics. `callees` stays exactly as it is. Whether unreachable calls should exist at all is `java-bytecode-tools-eit`, deliberately out of scope.

## Verified before this plan was written

| assumption | result |
|---|---|
| stmt ids identical across **independent** JavaViews (buildcg and cfg-index are separate processes) | 0 mismatches / 15,165 methods |
| `Call.getInvokableStmt()` resolves to an id | 169,920 of 169,928 |
| the 8 without an id are exactly the unreachable ones | yes |
| cost added to `buildcg` | +267 ms on 16.5 s |
| DuckDB `stmt_id` is the SAME identifier | yes — `StatementRowExtractor:31` → `StatementIdIndex.create(method)` |

---

### Task 1: A call site is its invoke statement

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CallGraphBuilder.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/output/CallGraphJsonWriter.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ForwardTracer.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DiscoveryResult.java`
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/RootedDiscovery.java`
- Modify: `python/org/mojo/tools/cfg_root.py`, `callsite_compat.py`, `calltree.py`, `j2ee/jspmap/jspmap.py`
- Modify: `ui/cfg_lookup.py`
- Modify: `test-fixtures/src/com/example/app/` — **add the fixture methods** (below)
- Modify: `docs/tools/buildcg.md`, `docs/tools/cfg-index.md`
- Tests: `CallGraphBuilderCallSitesTest`, `CfgIndexCommandIntegrationTest`, `RootedDiscoveryTest`, `test_cfg_root_db_equivalence.py`, `ui/tests/`, `test-fixtures/tests/test_cfg_index_callsites.sh`

**Interfaces produced:**
- `public record CallSite(String signature, int line, String stmtId)` (ForwardTracer) — `stmtId` is `""` when unreachable
- `public record CalleeEntry(String signature, Classification classification, int callSiteLine, String callSiteStmtId)` (DiscoveryResult)
- `CallGraphResult.callsites` becomes `Map<String, Map<String, List<CallSiteRef>>>` where `CallSiteRef` is `(String stmtId, int line)`
- JSON: `"callsites": { "<caller>": { "<callee>": [ {"stmtId": "<sig>#s5", "line": 10} ] } }`

---

- [ ] **Step 1: Add the fixture methods — the current fixture cannot exercise either bug**

No fixture method calls the same callee twice on one line, and **no fixture has a loop at all**. That is precisely why both bugs went unnoticed. Add to `test-fixtures/src/com/example/app/`:

```java
package com.example.app;

import java.util.List;

/** Fixture for call-site identity: same-line repeats, and one line spanning several blocks. */
public class CallSiteFixture {

  /** Two invokes of the SAME callee on ONE line. Must yield TWO children. */
  public String sameLineTwice(String a, String b) {
    return trim(a) + trim(b);   // two calls to trim() on one line
  }

  /** A for-each header: iterator(), hasNext(), next() all on one line, in DIFFERENT blocks. */
  public int forEachHeader(List<String> items) {
    int n = 0;
    for (String s : items) {    // several invokes, one line, several blocks
      n += s.length();
    }
    return n;
  }

  private String trim(String s) {
    return s.trim();
  }
}
```

Recompile the fixture classes the way `test-fixtures/lib-test.sh` does (`javac -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java`) and commit **both** the source and the `.class` files if the repo tracks them (check `git status`).

- [ ] **Step 2: Write the failing tests**

`java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CallGraphBuilderCallSitesTest.java` — add:

```java
  @Test
  void twoInvokesOfTheSameCalleeOnOneLineAreTwoCallSites() {
    String caller = "<com.example.app.CallSiteFixture: java.lang.String sameLineTwice(java.lang.String,java.lang.String)>";
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = result.callsites().get(caller);
    assertNotNull(sites, "fixture caller must have call sites");
    List<CallGraphBuilder.CallSiteRef> trims =
        sites.entrySet().stream()
            .filter(e -> e.getKey().contains("CallSiteFixture") && e.getKey().contains("trim"))
            .map(Map.Entry::getValue)
            .findFirst()
            .orElseThrow(() -> new AssertionError("no trim() call site recorded"));
    assertEquals(2, trims.size(), "two invokes on one line are TWO call sites, got " + trims);
    assertEquals(
        2,
        trims.stream().map(CallGraphBuilder.CallSiteRef::stmtId).distinct().count(),
        "the two call sites must have DISTINCT stmt ids");
    assertEquals(
        1,
        trims.stream().map(CallGraphBuilder.CallSiteRef::line).distinct().count(),
        "...but the SAME line -- which is exactly why line was the wrong identity");
  }

  @Test
  void everyFixtureCallSiteCarriesAStmtId() {
    // The fixture has no unreachable code, so EVERY call site must have an id. (On a real corpus
    // a handful do not -- those are statements in unreachable code, which belong to no block.)
    for (var caller : result.callsites().entrySet())
      for (var e : caller.getValue().entrySet())
        for (CallGraphBuilder.CallSiteRef ref : e.getValue())
          assertFalse(
              ref.stmtId().isEmpty(),
              "fixture call site has no stmt id: " + caller.getKey() + " -> " + e.getKey());
  }
```

`java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/CfgIndexCommandIntegrationTest.java` — add:

```java
  @Test
  void sameLineTwiceYieldsTwoChildrenWithDistinctStmtIds() throws Exception {
    Path out = outputDir.resolve("samelinetwice.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    String caller =
        "<com.example.app.CallSiteFixture: java.lang.String sameLineTwice(java.lang.String,java.lang.String)>";
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> children =
        (List<Map<String, Object>>) idx.get(caller).get("children");
    List<Map<String, Object>> trims =
        children.stream()
            .filter(c -> String.valueOf(c.get("methodSignature")).contains("trim"))
            .toList();
    assertEquals(2, trims.size(), "two invokes on one line => two children");
    assertEquals(
        2,
        trims.stream().map(c -> c.get("callSiteStmtId")).distinct().count(),
        "the two children must be distinguishable by callSiteStmtId");
    assertEquals(
        1,
        trims.stream().map(c -> c.get("callSiteLine")).distinct().count(),
        "...while sharing a line");
  }

  @Test
  void forEachHeaderDrilldownEdgesComeFromDifferentBlocks() throws Exception {
    Path out = outputDir.resolve("foreach.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    String caller =
        "<com.example.app.CallSiteFixture: int forEachHeader(java.util.List)>";
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> edges =
        (List<Map<String, Object>>) idx.get(caller).get("edges");
    List<Object> fromBlocks =
        edges.stream()
            .filter(e -> "drilldown".equals(e.get("kind")))
            .map(e -> e.get("fromBlock"))
            .toList();
    assertTrue(
        new java.util.HashSet<>(fromBlocks).size() > 1,
        "a for-each header's invokes live in DIFFERENT blocks, so their drilldown edges must "
            + "come from different blocks -- got " + fromBlocks);
  }

  @Test
  void everyDrilldownEdgeComesFromTheBlockContainingItsStatement() throws Exception {
    Path out = outputDir.resolve("blocks.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    for (var e : idx.entrySet()) {
      Map<String, Object> m = e.getValue();
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> blocks = (List<Map<String, Object>>) m.getOrDefault("blocks", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> children = (List<Map<String, Object>>) m.getOrDefault("children", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> edges = (List<Map<String, Object>>) m.getOrDefault("edges", List.of());

      // stmtId -> the block that contains it
      Map<Object, Object> stmtToBlock = new java.util.HashMap<>();
      for (Map<String, Object> b : blocks) {
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> stmts = (List<Map<String, Object>>) b.getOrDefault("stmts", List.of());
        for (Map<String, Object> s : stmts) stmtToBlock.put(s.get("stmtId"), b.get("id"));
      }
      // R<n> -> the child it came from (children with a stmtId get ref blocks, in order)
      List<Map<String, Object>> withStmt =
          children.stream().filter(c -> c.get("callSiteStmtId") != null).toList();
      for (Map<String, Object> edge : edges) {
        if (!"drilldown".equals(edge.get("kind"))) continue;
        int n = Integer.parseInt(String.valueOf(edge.get("toBlock")).substring(1));
        Object stmtId = withStmt.get(n).get("callSiteStmtId");
        assertEquals(
            stmtToBlock.get(stmtId),
            edge.get("fromBlock"),
            "drilldown edge must originate from the block CONTAINING its invoke statement, in "
                + e.getKey());
      }
    }
  }
```

- [ ] **Step 3: Run them and see them fail**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test -Dsurefire.failIfNoSpecifiedTests=false
```

Expected: compile errors (`CallSiteRef` does not exist; `callSiteStmtId` is never emitted), then, once those types exist, `sameLineTwiceYieldsTwoChildrenWithDistinctStmtIds` FAILS with 1 child instead of 2.

- [ ] **Step 4: `buildcg` records the statement**

`CallGraphBuilder.java`:

```java
  /** One invoke: the statement it lives in, and its source line. stmtId is "" when unreachable. */
  public record CallSiteRef(String stmtId, int line) {}

  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      Map<String, MethodLineRange> methodLines) {}
```

In `buildChaGraph`, build one `StatementIdIndex` per caller and map each call's statement through it.
Keep the callers sorted (byte-identical output is already a guarantee — do not regress it):

```java
    for (MethodSignature sig : sortedCallers) {
      String caller = sig.toString();
      SootMethod m = tracer.resolveMethod(caller);
      StatementIdIndex ids = StatementIdIndex.create(m);

      List<String> callees = new ArrayList<>();
      Map<String, List<CallSiteRef>> sites = new LinkedHashMap<>();
      for (CallGraph.Call call : cg.callsFrom(sig)) {
        String target = call.getTargetMethodSignature().toString();
        if (projectSigs.contains(target) && !callees.contains(target)) callees.add(target);

        Stmt st = call.getInvokableStmt();
        int line = stmtAnalyzer.stmtLine(st);
        if (line <= 0) continue;
        String stmtId = ids.globalId(st);   // null when the stmt is in NO block (unreachable)
        sites.computeIfAbsent(target, k -> new ArrayList<>())
             .add(new CallSiteRef(stmtId == null ? "" : stmtId, line));
      }
      // Deterministic order -- byte-identical buildcg output is an existing guarantee (d352963),
      // do NOT regress it. Sort the call-site list, and insert the callee keys in sorted order.
      sites.values().forEach(l -> l.sort(
          Comparator.comparing(CallSiteRef::stmtId).thenComparingInt(CallSiteRef::line)));
      Map<String, List<CallSiteRef>> orderedSites = new LinkedHashMap<>();
      sites.keySet().stream().sorted().forEach(k -> orderedSites.put(k, List.copyOf(sites.get(k))));

      if (!callees.isEmpty()) graph.put(caller, callees);
      if (!orderedSites.isEmpty()) callsites.put(caller, orderedSites);
    }
```

`sortedCallers` is the existing sorted caller list already introduced by `d352963` (the commit that
made buildcg byte-identical) -- reuse it, do not reintroduce an unordered `Set` iteration.

```java
```

`collapseCallsiteBridges` must merge **lists of `CallSiteRef`**, not lines. Preserve its existing
behaviour (redirect callers past bridge methods); only the value type changes.

`CallGraphJsonWriter` serialises the new shape. `CallSiteRef` is a record — Jackson writes
`{"stmtId": ..., "line": ...}` without help.

- [ ] **Step 5: `cfg-index` takes the block from the statement**

`ForwardTracer.java`:

```java
  /** One invoke: the resolved callee, its line, and its statement id ("" when unreachable). */
  public record CallSite(String signature, int line, String stmtId) {}
```

`buildCalleeProvider` reads the new `callsites` shape, emitting one `CallSite` per entry (and, as
today, a `CallSite(callee, 0, "")` for a callee in `callees` with no recorded call site). Keep the
sort by line ascending, unknown last.

`DiscoveryResult.CalleeEntry` gains `String callSiteStmtId`. `RootedDiscovery` carries it through.

In `buildMethodCFG`, **delete `findBlockForLine`** and take the block from the statement. Build the
map once, before the loop:

```java
    // stmtId -> the block containing it. Exact; no searching by line.
    Map<String, String> stmtToBlock = new HashMap<>();
    for (CfgBlock block : blockInfo.blocks())
      for (var stmt : block.stmts()) stmtToBlock.put(stmt.stmtId(), block.id());

    int refCount = 0;
    for (DiscoveryResult.CalleeEntry entry : callSites) {
      children.add(buildChildNode(
          entry.signature(), entry.classification(), entry.callSiteLine(), entry.callSiteStmtId()));

      // A call site with no stmt id is in unreachable code -- SootUp's getStmts() is a SUPERSET of
      // getBlocksSorted(), so such a statement belongs to no block. It really is called, so it gets
      // a child; but there is nowhere honest to hang a ref block or a drilldown edge. Do NOT turn
      // this into a throw -- a previous attempt did, and cfg-index died on a real corpus.
      String srcBlock = stmtToBlock.get(entry.callSiteStmtId());
      if (srcBlock == null) continue;

      String refBlockId = "R" + refCount++;
      blocks.add(new RefBlock(refBlockId, entry.signature(),
          extractClassName(entry.signature()), extractMethodName(entry.signature()), List.of()));
      edges.add(new CfgEdge(srcBlock, refBlockId, null, "drilldown", null));
    }
```

`buildChildNode` gains the stmt id and emits `callSiteStmtId` (omitted when empty).

Keep the "N call sites had no block (unreachable code)" INFO summary.

- [ ] **Step 6: Python consumers**

- `python/org/mojo/tools/callsite_compat.py` — `first_line` now reads a list of entries:
  ```python
  def first_line(value: int | list[int] | list[dict]) -> int:
      """The single call-site line a legacy consumer expects. 0 when unknown."""
      if not isinstance(value, list):
          return value or 0
      if not value:
          return 0
      head = value[0]
      return (head.get("line", 0) if isinstance(head, dict) else head) or 0
  ```
  Keep the `int` and `list[int]` branches: `db_index/calltree_loader.load_callsites` reads DuckDB and
  still returns scalars. Extend its unit tests to cover the new dict branch.
- `calltree.py`, `jspmap.py` — unchanged behaviour; they consume through `first_line`. They model a
  `(caller, callee)` edge and have nowhere to put a second call site.
- `ui/cfg_lookup.py` — index one entry per call site, taking the line from the entry:
  ```python
          for callee_sig, sites in callee_lines.items()
          for line in (s["line"] for s in sites)
  ```
- `python/org/mojo/tools/cfg_root.py` — the `--db` path already selects per `invocation` row and
  already has `stmt_id`. Emit it as `callSiteStmtId` on each child, so both paths carry the same
  identity. Extend `test_cfg_root_db_equivalence.py` to assert the two paths agree on
  `callSiteStmtId`.

- [ ] **Step 7: Docs**

`docs/tools/buildcg.md` — the `callsites` value is a list of `{stmtId, line}`, one per invoke
statement, keyed by the CHA-resolved target. State that **a call site is an invoke statement**: two
invokes of the same callee on one line are two call sites with the same line and different `stmtId`s.
State that `stmtId` is absent for a statement in unreachable code (SootUp's statement list is a
superset of its block graph).

`docs/tools/cfg-index.md` — `children[]` gains `callSiteStmtId`; two invokes of the same callee on one
line yield two children distinguishable only by it. The drilldown edge originates from the block
**containing** the invoke statement.

- [ ] **Step 8: Run everything**

```bash
cd java && mvn -pl bytecode-analysis,bytecode-cli -am test -Dsurefire.failIfNoSpecifiedTests=false
cd python && uv run pytest -q --ignore=mutants
cd ui && uv run pytest -q
./test-fixtures/run-e2e.sh
```

All green. Existing tests whose expected *counts* change (a method that calls something twice on one
line now has more children) are legitimate corrections — **report each with old and new value.** Do
not weaken any other assertion.

- [ ] **Step 9: Verify on a REAL corpus — the suite passing is NOT sufficient**

A previous change passed the whole suite and still killed cfg-index on jdtcore. **Do not suppress
stderr.**

```bash
cd java && mvn -q -pl bytecode-cli -am package -DskipTests
cd /home/dev/code/java-bytecode-tools
JAR=~/.m2/repository/eclipse/jdtcore/3.1.0/jdtcore-3.1.0.jar
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/id-cg.json
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" cfg-index --call-graph /tmp/id-cg.json --cfg-output /tmp/id-idx.json

# call sites emitted -- expect 169,920 (up from 161,821: the 7,906 that used to collapse)
jq '[.refIndex[].children[]? | select(.callSiteStmtId != null)] | length' /tmp/id-idx.json

# byte-identical across runs
./scripts/bytecode.sh --prefix org.eclipse.jdt. "$JAR" buildcg --output /tmp/id-cg2.json
cmp /tmp/id-cg.json /tmp/id-cg2.json && echo "buildcg deterministic"
```

cfg-index must COMPLETE with no exception, and report ~169,920 call sites.

- [ ] **Step 10: Commit — one commit, everything**

```bash
git add -A java python ui test-fixtures docs
git commit -m "fix(cfg-index): a call site is an invoke statement, not a (callee, line)

buildcg accumulated call-site lines per (caller, target), so two invokes of the
same target on the same source line collapsed into one call site. Measured on
jdtcore: 7,906 call sites lost. The children schema had no field that could tell
two such children apart, so it was a limit of the representation.

And buildMethodCFG hung each drilldown edge off findBlockForLine() -- the FIRST
block containing that line. A for-each header puts iterator(), hasNext() and
next() on ONE line in THREE blocks, so every edge hung off the first: a smaller
instance of the fabricated-location problem the previous change set out to delete.

Both had one cause: we carried the line when we should have carried the statement.

callsites now records {stmtId, line} per invoke, using the StatementIdIndex id
that the DuckDB invocation table ALREADY keys on -- so this does not invent a
model, it makes the JSON path agree with the one that was already right.
findBlockForLine is deleted; the drilldown edge's block comes from the statement.

A statement with no block has no id: 'has no stmtId' and 'is unreachable' are the
same fact, so the edge case falls out rather than needing a rule.

Fixtures added for both shapes -- no fixture called the same callee twice on one
line, and none had a loop at all, which is exactly why both bugs went unnoticed.

Closes java-bytecode-tools-68t, java-bytecode-tools-rmy."
```

Then `bd close java-bytecode-tools-68t` and `bd close java-bytecode-tools-rmy`.
