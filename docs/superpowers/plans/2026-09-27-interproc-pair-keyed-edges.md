# Inter-procedural Pair-Keyed DDG Edges Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `InterProcEdgeBuilder` do its per-method work once instead of once per call edge, and emit each inter-procedural DDG edge exactly once.

**Architecture:** One pass over `nodes` builds an `Index` of five maps; both edge passes read from it. `calls` is reduced to distinct `(caller, callee)` pairs and the output is collected into a `LinkedHashSet`, so a callee invoked from *k* statements costs *k* work and yields *k* distinct edges rather than *k²* of each.

**Tech Stack:** Java 21, Maven, JUnit 5, `java.util` collections only — no new dependency.

**Spec:** `docs/superpowers/specs/2026-09-27-interproc-pair-keyed-edges-design.md`

## Global Constraints

- **Reflection over the class file, functional core:** the builder stays a pure function of its arguments. No field mutation on `InterProcEdgeBuilder`; every index is a local built inside `build()`.
- **No `Optional`, no `X | None`, no null checks.** Absent lookups return `List.of()` / `Map.of()` via `getOrDefault`, and an absent member is the empty collection.
- **`extractSubSignature` must stay `public` and non-final.** Task 1's gate test subclasses `InterProcEdgeBuilder` and overrides it to count calls. Making it private or static breaks the only guard against the regression.
- **No reason code, edge kind or output field changes meaning.** The set of distinct edges must be byte-identical; only duplicate entries disappear.
- **Never bypass the pre-commit hooks** (`--no-verify`). They run google-java-format, Talisman, the full Java + Python suites, and the bash E2E on every commit.
- **Client confidentiality:** no client name, class name or output in code, tests, fixtures, docs or commit messages. Describe findings generically.
- Existing fixtures only — `test-fixtures/src` already holds the multi-call-site cases this plan needs.

## Review Focus

Five conditions the spec implies that no unit's happy path exercises. Each has a test assigned to the task that owns the code.

1. **A call edge whose caller has no matching invoke node at all** (calltree says A→B; the DDG holds no invoke statement in A with B's sub-signature, e.g. the callee was inlined or the statement was unreachable). Expected: no edges, no exception. → Task 2.
2. **A callee with a RETURN node reached only through `INVOKE`, never `ASSIGN_INVOKE`** (the result is discarded). Expected: PARAM edges yes, RETURN edges no — a discarded return value has no destination. → Task 1.
3. **Two callees in one caller sharing a sub-signature** (`A.find(int)` and `B.find(int)`). Sub-signature matching deliberately cross-matches these, and the spec keeps that looseness. Expected: today's behaviour preserved exactly — both call sites match both callees. → Task 1.
4. **A call edge that is its own caller** (direct recursion; `test-fixtures/src` has `RecursionService.recurse`). Expected: the pair `(m, m)` resolves against `m`'s own nodes and emits edges, exactly once. → Task 2.
5. **A LOCAL edge into a call site whose `from` node is absent from `nodes`** (a dangling edge). Expected: skipped, no `NullPointerException` — today's `nodeIndex.get(...) == null` continue must survive the move into `localEdgesByTo`. → Task 3.

---

## File Structure

| File | Responsibility after this plan |
|---|---|
| `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java` | One `Index` built once; two passes that read it; pair-keyed iteration; set-valued output. The only file whose behaviour changes. |
| `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java` | The 34 existing tests, plus the work-count gate, the duplicate-emission tests, and the five Review Focus cases. |
| `test-fixtures/tests/test_ddg_inter_cfg.sh` | Adds the no-duplicate-edges assertion on real pipeline output, with the population printed. |
| `test-fixtures/tests/test_ddg_slice.sh` | Adds the no-duplicate-edges assertion on a slice over a multi-call-site pair. |
| `docs/tools/ddg-inter-cfg.md` | States that the pair is the edge identity and that duplicate call sites collapse. |

No file is created. `InterProcEdgeBuilder.java` is 215 lines and stays one file: the `Index` is a private record inside it, because nothing outside the class may build one.

---

### Task 1: The `Index` — one pass over nodes, no behaviour change

Replaces every per-call-edge recomputation with a lookup. Deletes the two `Map`-taking public overloads added by `e8f50b5`, which have no production caller.

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java` (whole file)
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces, for Tasks 2 and 3:
  - `private record Index(Map<String, DdgNode> nodeIndex, Map<String, Map<String, List<DdgNode>>> callSitesByCaller, Map<String, List<ParamTarget>> paramTargetsByMethod, Map<String, List<DdgNode>> returnNodesByMethod)`
  - `private static Index index(List<DdgNode> nodes)`
  - `private List<DdgEdge> paramEdges(Index index, List<DdgEdge> localEdges, List<CallTreeEdge> calls)`
  - `private List<DdgEdge> returnEdges(Index index, List<CallTreeEdge> calls)`
  - Public surface, unchanged from before `e8f50b5`: `build(List<DdgNode>, List<DdgEdge>, List<CallTreeEdge>)`, `buildParamEdges(List<DdgNode>, List<DdgEdge>, List<CallTreeEdge>)`, `buildReturnEdges(List<DdgNode>, List<CallTreeEdge>)`, `extractSubSignature(String)`, `extractArgLocal(String, int)`, `isConstantArg(String)`, `findReachingDefId(String, String, List<DdgEdge>, Map<String, DdgNode>)`.

- [ ] **Step 1: Write the failing work-count gate**

Append to `InterProcEdgeBuilderTest.java`. This is the only guard against the recomputation creeping back, so it comes first. It counts `extractSubSignature` calls while holding the caller's node count fixed and varying only the number of call edges: the count may grow by at most one per added call edge, never by one per caller node.

```java
  // --- Work-count gate: per-method work must not be redone per call edge ---

  /** Counts sub-signature computations. extractSubSignature must stay public and non-final. */
  private static class CountingBuilder extends InterProcEdgeBuilder {
    int subSignatureCalls = 0;

    @Override
    public String extractSubSignature(String methodSignature) {
      subSignatureCalls++;
      return super.extractSubSignature(methodSignature);
    }
  }

  private static String target(int i) {
    return "<com.example.Target" + i + ": int compute" + i + "()>";
  }

  /** One caller with 10 invoke sites, and 10 callees each holding one RETURN node. */
  private static List<DdgNode> tenSitesTenCallees() {
    String caller = "<com.example.Caller: void main()>";
    List<DdgNode> out = new ArrayList<>();
    for (int i = 0; i < 10; i++) {
      out.add(
          callNode(
              caller,
              "s" + i,
              "r" + i + " = staticinvoke " + target(i) + "()",
              StmtKind.ASSIGN_INVOKE,
              target(i)));
      out.add(node(target(i), "r0", "return " + i, StmtKind.RETURN));
    }
    return out;
  }

  private static int subSignatureCallsFor(int callEdges) {
    CountingBuilder counting = new CountingBuilder();
    List<CallTreeEdge> calls = new ArrayList<>();
    for (int i = 0; i < callEdges; i++) {
      calls.add(call("<com.example.Caller: void main()>", target(i)));
    }
    counting.build(tenSitesTenCallees(), List.of(), calls);
    return counting.subSignatureCalls;
  }

  @Test
  void subSignatureWorkGrowsWithCallEdgesNotWithCallerNodes() {
    int one = subSignatureCallsFor(1);
    int ten = subSignatureCallsFor(10);
    assertTrue(
        ten - one <= 9,
        "adding 9 call edges to a caller with 10 invoke nodes must cost at most 9 more"
            + " sub-signature computations, not 9 x 10 x 2 passes; was "
            + one
            + " -> "
            + ten
            + " (delta "
            + (ten - one)
            + ")");
  }
```

Add `import java.util.ArrayList;` to the test file's imports.

- [ ] **Step 2: Run it and watch it fail**

```bash
cd java && mvn -q -pl bytecode-analysis -am \
  -Dtest=InterProcEdgeBuilderTest#subSignatureWorkGrowsWithCallEdgesNotWithCallerNodes \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: FAIL — `was 40 -> 400 (delta 360)`. Those are the measured values on the pre-task tree. A delta anywhere near 9 means the fixture is not exercising the per-call-edge path; stop and check `tenSitesTenCallees` really gives the caller 10 invoke nodes.

- [ ] **Step 3: Add the `Index` record and its one building pass**

In `InterProcEdgeBuilder.java`, below the existing `private record ParamTarget(DdgNode node, int index) {}`:

```java
  /**
   * Everything the two passes need, keyed for O(1) lookup. Built once per build(): each map here
   * replaces work that was previously redone for every call edge, and again for every duplicate
   * call site of the same pair.
   */
  private record Index(
      Map<String, DdgNode> nodeIndex,
      Map<String, Map<String, List<DdgNode>>> callSitesByCaller,
      Map<String, List<ParamTarget>> paramTargetsByMethod,
      Map<String, List<DdgNode>> returnNodesByMethod) {

    List<DdgNode> callSites(String caller, String calleeSubSignature) {
      return callSitesByCaller.getOrDefault(caller, Map.of()).getOrDefault(calleeSubSignature, List.of());
    }

    List<ParamTarget> paramTargets(String callee) {
      return paramTargetsByMethod.getOrDefault(callee, List.of());
    }

    List<DdgNode> returnNodes(String callee) {
      return returnNodesByMethod.getOrDefault(callee, List.of());
    }
  }

  private Index index(List<DdgNode> nodes) {
    Map<String, DdgNode> nodeIndex = new HashMap<>();
    Map<String, Map<String, List<DdgNode>>> callSitesByCaller = new HashMap<>();
    Map<String, List<ParamTarget>> paramTargetsByMethod = new HashMap<>();
    Map<String, List<DdgNode>> returnNodesByMethod = new HashMap<>();
    for (DdgNode node : nodes) {
      nodeIndex.put(node.id(), node);
      switch (node.kind()) {
        case ASSIGN_INVOKE, INVOKE ->
            callSitesByCaller
                .computeIfAbsent(node.method(), m -> new HashMap<>())
                .computeIfAbsent(
                    extractSubSignature((String) node.call().get("targetMethodSignature")),
                    s -> new ArrayList<>())
                .add(node);
        case IDENTITY -> {
          Matcher parameter = PARAM_IDENTITY.matcher(node.stmt());
          if (parameter.find()) {
            paramTargetsByMethod
                .computeIfAbsent(node.method(), m -> new ArrayList<>())
                .add(new ParamTarget(node, Integer.parseInt(parameter.group(1))));
          }
        }
        case RETURN ->
            returnNodesByMethod.computeIfAbsent(node.method(), m -> new ArrayList<>()).add(node);
        default -> {}
      }
    }
    return new Index(nodeIndex, callSitesByCaller, paramTargetsByMethod, returnNodesByMethod);
  }
```

Add `import java.util.HashMap;` to the main file's imports. `index` is an instance method, not static, because it calls the overridable `extractSubSignature`.

- [ ] **Step 4: Rewrite the two passes to read the `Index`**

Replace the four public methods `buildReturnEdges` (both overloads, lines 52–87) and `buildParamEdges` (both overloads, lines 163–214) with these. The `Map`-taking overloads are deleted outright.

```java
  public List<DdgEdge> build(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    Index index = index(nodes);
    List<DdgEdge> result = new ArrayList<>();
    result.addAll(paramEdges(index, localEdges, calls));
    result.addAll(returnEdges(index, calls));
    return result;
  }

  /**
   * Builds RETURN edges from callee RETURN nodes to caller ASSIGN_INVOKE call sites.
   *
   * <p>An INVOKE call site discards the result, so it is not a destination for a RETURN edge.
   */
  public List<DdgEdge> buildReturnEdges(List<DdgNode> nodes, List<CallTreeEdge> calls) {
    return returnEdges(index(nodes), calls);
  }

  private List<DdgEdge> returnEdges(Index index, List<CallTreeEdge> calls) {
    List<DdgEdge> edges = new ArrayList<>();
    for (CallTreeEdge call : calls) {
      List<DdgNode> assignInvokeNodes =
          index.callSites(call.fromSig(), extractSubSignature(call.to())).stream()
              .filter(node -> node.kind() == StmtKind.ASSIGN_INVOKE)
              .toList();
      for (DdgNode returnNode : index.returnNodes(call.to())) {
        for (DdgNode assignInvokeNode : assignInvokeNodes) {
          edges.add(new DdgEdge(returnNode.id(), assignInvokeNode.id(), new ReturnEdge()));
        }
      }
    }
    return edges;
  }

  /**
   * PARAM edges: connect the reaching definition of each argument at the call site to the
   * corresponding {@code @parameterN} IDENTITY node in the callee. A constant argument has no
   * reaching definition, so it gets a CONST_PARAM edge from the call site instead, carrying the
   * literal.
   *
   * <p>Skips: {@code @this} identity, parameters with no argument at the call site, non-constant
   * arguments with no reaching definition.
   */
  public List<DdgEdge> buildParamEdges(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    return paramEdges(index(nodes), localEdges, calls);
  }

  private List<DdgEdge> paramEdges(
      Index index, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    List<DdgEdge> edges = new ArrayList<>();
    for (CallTreeEdge call : calls) {
      List<ParamTarget> paramTargets = index.paramTargets(call.to());
      for (DdgNode callSiteNode : index.callSites(call.fromSig(), extractSubSignature(call.to()))) {
        for (ParamTarget target : paramTargets) {
          String argLocal = extractArgLocal(callSiteNode.stmt(), target.index());
          if (argLocal.isEmpty()) continue;
          if (isConstantArg(argLocal)) {
            edges.add(
                new DdgEdge(callSiteNode.id(), target.node().id(), new ConstParamEdge(argLocal)));
            continue;
          }
          String reachingDefId =
              findReachingDefId(callSiteNode.id(), argLocal, localEdges, index.nodeIndex());
          if (reachingDefId.isEmpty()) continue;
          edges.add(new DdgEdge(reachingDefId, target.node().id(), new ParamEdge()));
        }
      }
    }
    return edges;
  }
```

Delete the now-unused private `matchesSubSignature` method (lines 102–105) and the `Collectors` and `Stream` imports if nothing else uses them.

- [ ] **Step 5: Run the gate and watch it pass**

```bash
cd java && mvn -q -pl bytecode-analysis -am \
  -Dtest=InterProcEdgeBuilderTest#subSignatureWorkGrowsWithCallEdgesNotWithCallerNodes \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: PASS. The delta is now 9: ten invoke nodes indexed once, plus one callee sub-signature per call edge.

- [ ] **Step 6: Run the whole existing test class — none of the 34 may be edited**

```bash
cd java && mvn -q -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: PASS, 35 tests. If any of the original 34 fails, the behaviour changed and this task did not: do **not** edit the test. Read it, find what moved, and fix the code — a test you must weaken to make this pass is a finding to report.

- [ ] **Step 7: Write the two Review Focus tests this task owns**

Review Focus #2 (a discarded return value has no destination) and #3 (two callees sharing a sub-signature cross-match, and must keep doing so). Append to `InterProcEdgeBuilderTest.java`:

```java
  // Review Focus #2: INVOKE discards the result, so it is not a RETURN destination.
  @Test
  void aDiscardedReturnValueGetsParamEdgesButNoReturnEdge() {
    String caller = "<com.example.Caller: void main()>";
    String callee = "<com.example.Sink: void accept(int)>";
    DdgNode invoke =
        callNode(caller, "s0", "staticinvoke " + callee + "(x)", StmtKind.INVOKE, callee);
    DdgNode def = node(caller, "s1", "x = 1", StmtKind.ASSIGN);
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(
            List.of(invoke, def, param, ret),
            List.of(new DdgEdge(def.id(), invoke.id(), new LocalEdge())),
            List.of(call(caller, callee)));

    assertEquals(
        List.of(new DdgEdge(def.id(), param.id(), new ParamEdge())),
        edges,
        "an INVOKE site takes a PARAM edge and no RETURN edge");
  }

  // Review Focus #3: sub-signature matching is deliberately loose so interface dispatch resolves.
  // Two callees with the same sub-signature therefore cross-match, and that must not change here.
  @Test
  void twoCalleesSharingASubSignatureBothMatchBothCallSites() {
    String caller = "<com.example.Caller: void main()>";
    String first = "<com.example.A: int find(int)>";
    String second = "<com.example.B: int find(int)>";
    DdgNode toA = callNode(caller, "s0", "r0 = a.find(k)", StmtKind.ASSIGN_INVOKE, first);
    DdgNode toB = callNode(caller, "s1", "r1 = b.find(k)", StmtKind.ASSIGN_INVOKE, second);
    DdgNode returnA = node(first, "r0", "return 1", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(List.of(toA, toB, returnA), List.of(), List.of(call(caller, first)));

    assertEquals(
        2,
        edges.size(),
        "A.find and B.find share the sub-signature find(int), so both sites are destinations");
    assertTrue(edges.contains(new DdgEdge(returnA.id(), toA.id(), new ReturnEdge())));
    assertTrue(edges.contains(new DdgEdge(returnA.id(), toB.id(), new ReturnEdge())));
  }
```

- [ ] **Step 8: Run them**

```bash
cd java && mvn -q -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: PASS, 37 tests. Both tests describe behaviour that already holds, so they pass on the first run — that is correct for a characterisation test, and it is the reason they are written *after* the refactor rather than as its driver.

- [ ] **Step 9: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java
git diff --cached --name-only
git commit -F - <<'MSG'
refactor(bytecode-analysis): index the DDG once, not once per call edge

The method-sig index removed one scan; the other three hot lines were
recomputation. Every per-call-edge filter -- the @parameterN regex, the
sub-signature match, the RETURN selection -- is now a lookup into an Index
built once per build(). The two Map-taking overloads added alongside the
method-sig index are deleted: nothing in main called them.

A gate test subclasses the builder and counts extractSubSignature calls. With
a caller of 10 invoke nodes, going from 1 to 10 call edges cost 360 extra
computations; it now costs 9. That test is the only thing that would notice
the recomputation coming back, so it lands first.

No behaviour change: all 34 existing tests pass unedited.
MSG
```

---

### Task 2: Pairs and a set — stop emitting the same edge k times

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java`

**Interfaces:**
- Consumes from Task 1: `private record Index(...)`, `private Index index(List<DdgNode>)`, `private List<DdgEdge> paramEdges(Index, List<DdgEdge>, List<CallTreeEdge>)`, `private List<DdgEdge> returnEdges(Index, List<CallTreeEdge>)`.
- Produces for Task 3: `private record CallPair(String caller, String callee)`, `private static Collection<CallPair> pairs(List<CallTreeEdge> calls)`, and both passes now take `Collection<CallPair>` in place of `List<CallTreeEdge>`.

- [ ] **Step 1: Write the failing duplicate-emission test**

This is the finding. Append to `InterProcEdgeBuilderTest.java`:

```java
  // --- One edge per fact: k call sites of one pair must not emit k copies ---

  @Test
  void twoCallSitesOfOnePairEmitOneEdgePerFactNotFour() {
    String caller = "<com.example.Caller: void main()>";
    String callee = "<com.example.Foo: int compute(int)>";
    DdgNode firstSite =
        callNode(caller, "s1", "r1 = staticinvoke " + callee + "(a)", StmtKind.ASSIGN_INVOKE, callee);
    DdgNode secondSite =
        callNode(caller, "s3", "r3 = staticinvoke " + callee + "(b)", StmtKind.ASSIGN_INVOKE, callee);
    DdgNode defA = node(caller, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode defB = node(caller, "s2", "b = 2", StmtKind.ASSIGN);
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return v", StmtKind.RETURN);

    List<DdgEdge> localEdges =
        List.of(
            new DdgEdge(defA.id(), firstSite.id(), new LocalEdge()),
            new DdgEdge(defB.id(), secondSite.id(), new LocalEdge()));
    // calltree emits one edge per invoke statement, so this pair appears twice.
    List<CallTreeEdge> calls = List.of(call(caller, callee), call(caller, callee));

    List<DdgEdge> edges =
        builder.build(
            List.of(firstSite, secondSite, defA, defB, param, ret), localEdges, calls);

    assertEquals(
        List.of(
            new DdgEdge(defA.id(), param.id(), new ParamEdge()),
            new DdgEdge(defB.id(), param.id(), new ParamEdge()),
            new DdgEdge(ret.id(), firstSite.id(), new ReturnEdge()),
            new DdgEdge(ret.id(), secondSite.id(), new ReturnEdge())),
        edges,
        "two call sites give two PARAM and two RETURN edges, each stated once");
  }

  @Test
  void noEdgeIsEmittedTwiceForAPairWithThreeCallSites() {
    String caller = "<com.example.Caller: void main()>";
    String callee = "<com.example.Foo: void log(java.lang.String)>";
    List<DdgNode> nodes = new ArrayList<>();
    for (int i = 0; i < 3; i++) {
      nodes.add(
          callNode(
              caller,
              "s" + i,
              "staticinvoke " + callee + "(\"m\")",
              StmtKind.INVOKE,
              callee));
    }
    nodes.add(node(callee, "p0", "m := @parameter0: java.lang.String", StmtKind.IDENTITY));
    List<CallTreeEdge> calls =
        List.of(call(caller, callee), call(caller, callee), call(caller, callee));

    List<DdgEdge> edges = builder.build(nodes, List.of(), calls);

    assertEquals(
        edges.size(),
        new java.util.LinkedHashSet<>(edges).size(),
        "0 duplicates required out of " + edges.size() + " edges emitted");
    assertEquals(3, edges.size(), "three call sites, one CONST_PARAM edge each");
  }
```

Note the second test prints the population beside the zero: `0 duplicates out of N`. A count of zero with no denominator is a claim, not a result.

- [ ] **Step 2: Run both and watch them fail**

```bash
cd java && mvn -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test 2>&1 | grep -E "Tests run|twoCallSites|noEdgeIs|expected"
```

Expected: FAIL, both. The first reports 8 edges where 4 are expected (each of the 4 facts stated twice). The second reports 9 edges where 3 are expected, and the duplicate assertion reports 3 distinct out of 9.

- [ ] **Step 3: Reduce calls to distinct pairs and collect into a set**

In `InterProcEdgeBuilder.java`, add the record beside `ParamTarget`:

```java
  /**
   * The identity of an inter-procedural edge. calltree emits one call edge per invoke statement,
   * but these passes resolve a call site from the caller's own nodes, so k statements of one pair
   * would otherwise do k-squared work and state every edge k times.
   */
  private record CallPair(String caller, String callee) {}

  private static Collection<CallPair> pairs(List<CallTreeEdge> calls) {
    Set<CallPair> distinct = new LinkedHashSet<>();
    for (CallTreeEdge call : calls) distinct.add(new CallPair(call.fromSig(), call.to()));
    return distinct;
  }
```

Change `build` to collect into a set, and both passes to take pairs:

```java
  public List<DdgEdge> build(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    Index index = index(nodes);
    Collection<CallPair> pairs = pairs(calls);
    Set<DdgEdge> distinct = new LinkedHashSet<>(paramEdges(index, localEdges, pairs));
    distinct.addAll(returnEdges(index, pairs));
    return List.copyOf(distinct);
  }

  public List<DdgEdge> buildReturnEdges(List<DdgNode> nodes, List<CallTreeEdge> calls) {
    return List.copyOf(new LinkedHashSet<>(returnEdges(index(nodes), pairs(calls))));
  }

  public List<DdgEdge> buildParamEdges(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    return List.copyOf(new LinkedHashSet<>(paramEdges(index(nodes), localEdges, pairs(calls))));
  }
```

In `returnEdges` and `paramEdges`, change the parameter type from `List<CallTreeEdge> calls` to `Collection<CallPair> pairs`, the loop variable to `for (CallPair pair : pairs)`, and every `call.fromSig()` to `pair.caller()` and `call.to()` to `pair.callee()`. Add `import java.util.Collection;`, `import java.util.LinkedHashSet;` and `import java.util.Set;`.

- [ ] **Step 4: Run both and watch them pass**

```bash
cd java && mvn -q -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: PASS, 39 tests.

- [ ] **Step 5: Prove the duplicate gate can fail**

A gate never observed failing is an unvalidated gate. Temporarily replace `Set<CallPair> distinct = new LinkedHashSet<>();` in `pairs` with `List<CallPair> distinct = new ArrayList<>();` (and the return type with `List<CallPair>`), then re-run:

```bash
cd java && mvn -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test 2>&1 | grep -E "noEdgeIs|Tests run:"
```

Expected: FAIL — `noEdgeIsEmittedTwiceForAPairWithThreeCallSites` reports 3 distinct out of 9. **Revert the edit** and re-run to green before continuing. Record the observed failure in the ledger; without it, the zero is unearned.

- [ ] **Step 6: Write the two Review Focus tests this task owns**

Review Focus #1 (a call edge with no matching invoke node) and #4 (direct recursion). Append:

```java
  // Review Focus #1: calltree says A -> B but no statement in A invokes B's sub-signature.
  @Test
  void aCallEdgeWithNoMatchingInvokeNodeEmitsNothing() {
    String caller = "<com.example.Caller: void main()>";
    String callee = "<com.example.Gone: int vanished(int)>";
    DdgNode unrelated =
        callNode(
            caller,
            "s0",
            "r0 = staticinvoke <com.example.Other: int elsewhere()>()",
            StmtKind.ASSIGN_INVOKE,
            "<com.example.Other: int elsewhere()>");
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return v", StmtKind.RETURN);

    assertEquals(
        List.of(),
        builder.build(List.of(unrelated, param, ret), List.of(), List.of(call(caller, callee))),
        "the caller holds no call site for this callee, so there is nothing to connect");
  }

  // Review Focus #4: direct recursion -- the pair (m, m) resolves against m's own nodes.
  @Test
  void directRecursionEmitsItsEdgesExactlyOnce() {
    String method = "<com.example.Rec: int recurse(int)>";
    DdgNode site =
        callNode(method, "s1", "r1 = staticinvoke " + method + "(n)", StmtKind.ASSIGN_INVOKE, method);
    DdgNode def = node(method, "s0", "n = 1", StmtKind.ASSIGN);
    DdgNode param = node(method, "p0", "k := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(method, "r0", "return k", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(
            List.of(site, def, param, ret),
            List.of(new DdgEdge(def.id(), site.id(), new LocalEdge())),
            List.of(call(method, method), call(method, method)));

    assertEquals(
        List.of(
            new DdgEdge(def.id(), param.id(), new ParamEdge()),
            new DdgEdge(ret.id(), site.id(), new ReturnEdge())),
        edges,
        "one PARAM and one RETURN edge, although the pair appears twice in calls");
  }
```

- [ ] **Step 7: Run the module suite**

```bash
cd java && mvn -q -pl bytecode-analysis -am test
```

Expected: PASS, whole module green, 41 tests in `InterProcEdgeBuilderTest`.

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java
git diff --cached --name-only
git commit -F - <<'MSG'
fix(bytecode-analysis): emit each inter-procedural DDG edge once

calltree has emitted one call edge per invoke statement since call-site edges
landed, but these passes resolve the call site from the caller's own nodes and
key only on (caller, callee). A pair invoked from k statements therefore did
k-squared work and stated every edge k times: 47% of the inter-procedural
edges on a real corpus were exact duplicates, and no consumer absorbed them --
the slice builder and the Prolog extractor both append unconditionally.

calls is now reduced to distinct pairs and the output collected into a
LinkedHashSet, so the same fact is stated once. The distinct edge set is
unchanged; only duplicate entries disappear.

The duplicate gate was observed failing -- 3 distinct of 9 emitted -- with the
pair dedup reverted, before the zero was trusted.
MSG
```

---

### Task 3: Index the LOCAL edges by their target

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java:227-300` (the four `findReachingDef_*` tests)

**Interfaces:**
- Consumes from Tasks 1 and 2: `Index`, `index(List<DdgNode>)`, `CallPair`, `pairs(List<CallTreeEdge>)`, `paramEdges(Index, List<DdgEdge>, Collection<CallPair>)`.
- Produces: `public String findReachingDefId(String callSiteNodeId, String argLocal, Map<String, List<DdgEdge>> edgesByTarget, Map<String, DdgNode> nodeIndex)` — the third parameter changes from `List<DdgEdge>`. `paramEdges` takes `Map<String, List<DdgEdge>> localEdgesByTarget` in place of `List<DdgEdge> localEdges`.

**The `instanceof LocalEdge` check stays inside `findReachingDefId`.** The grouping is a pre-filter for speed, not a replacement for the semantic guard: `findReachingDef_skipsNonLocalEdges` passes a `HeapEdge` and expects `""`, and that test must keep meaning what it says. Removing the check to "avoid duplication" would make that test pass for the wrong reason.

- [ ] **Step 1: Write the failing test for the new signature and for Review Focus #5**

Append to `InterProcEdgeBuilderTest.java`:

```java
  // Review Focus #5: a LOCAL edge whose source node is not in nodes must be skipped, not thrown on.
  @Test
  void aLocalEdgeWithADanglingSourceIsSkipped() {
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    String absent = CALLER + "#s99";
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(absent, callSite.id(), new LocalEdge())));

    assertEquals(
        "",
        builder.findReachingDefId(
            callSite.id(), "a", edgesByTarget, Map.of(callSite.id(), callSite)),
        "the edge names a node that does not exist, so there is no reaching definition");
  }
```

Then change the third argument of the four existing `findReachingDef_*` tests (`InterProcEdgeBuilderTest.java:227-300`) from a list to a map keyed on the call site. In each, replace

```java
    List<DdgEdge> localEdges = List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge()));
```

with

```java
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge())));
```

and the call from `builder.findReachingDefId(callSite.id(), "a", localEdges, nodeIndex)` to
`builder.findReachingDefId(callSite.id(), "a", edgesByTarget, nodeIndex)`. In
`findReachingDef_identityNode` the source variable is `identity`, and in
`findReachingDef_skipsNonLocalEdges` the edge is a `HeapEdge` — keep both exactly as they are
apart from the wrapping. **The four assertions do not change.** This is a call-shape change, not a
weakening; if an assertion needs touching, stop and report it.

- [ ] **Step 2: Run and watch it fail**

```bash
cd java && mvn -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test 2>&1 | grep -E "ERROR|cannot be applied|Tests run:"
```

Expected: COMPILATION FAILURE — `findReachingDefId` cannot be applied to `(String, String, Map<String,List<DdgEdge>>, Map<String,DdgNode>)`. A compile error is the correct RED here: the signature the tests demand does not exist yet.

- [ ] **Step 3: Change the signature and add the grouping**

In `InterProcEdgeBuilder.java`, replace `findReachingDefId` (lines 127–142) with:

```java
  /**
   * Find the reaching-def node ID for a given local at a call site, among the LOCAL edges pointing
   * at it. Returns empty string if there is none.
   *
   * <p>The edges are pre-grouped by target, but the LocalEdge check stays here: grouping is a
   * lookup, not a semantic filter, and a caller passing a heap edge must still get nothing.
   */
  public String findReachingDefId(
      String callSiteNodeId,
      String argLocal,
      Map<String, List<DdgEdge>> edgesByTarget,
      Map<String, DdgNode> nodeIndex) {
    for (DdgEdge edge : edgesByTarget.getOrDefault(callSiteNodeId, List.of())) {
      if (!(edge.edgeInfo() instanceof LocalEdge)) continue;
      DdgNode fromNode = nodeIndex.get(edge.from());
      if (fromNode == null) continue;
      String stmt = fromNode.stmt();
      if (stmt.startsWith(argLocal + " = ") || stmt.startsWith(argLocal + " := ")) return edge.from();
    }
    return "";
  }

  private static Map<String, List<DdgEdge>> byTarget(List<DdgEdge> edges) {
    Map<String, List<DdgEdge>> grouped = new HashMap<>();
    for (DdgEdge edge : edges) {
      if (edge.edgeInfo() instanceof LocalEdge) {
        grouped.computeIfAbsent(edge.to(), t -> new ArrayList<>()).add(edge);
      }
    }
    return grouped;
  }
```

`nodeIndex.get(edge.from()) == null` is a genuine absence check on a map lookup, not a defensive guard, and it is the behaviour `aLocalEdgeWithADanglingSourceIsSkipped` pins.

Change `paramEdges`'s parameter from `List<DdgEdge> localEdges` to `Map<String, List<DdgEdge>> localEdgesByTarget`, pass it through to `findReachingDefId`, and group once at each public entry point:

```java
  public List<DdgEdge> build(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    Index index = index(nodes);
    Collection<CallPair> pairs = pairs(calls);
    Set<DdgEdge> distinct = new LinkedHashSet<>(paramEdges(index, byTarget(localEdges), pairs));
    distinct.addAll(returnEdges(index, pairs));
    return List.copyOf(distinct);
  }

  public List<DdgEdge> buildParamEdges(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    return List.copyOf(
        new LinkedHashSet<>(paramEdges(index(nodes), byTarget(localEdges), pairs(calls))));
  }
```

- [ ] **Step 4: Run and watch it pass**

```bash
cd java && mvn -q -pl bytecode-analysis -am -Dtest=InterProcEdgeBuilderTest \
  -Dsurefire.failIfNoSpecifiedTests=false test
```

Expected: PASS, 42 tests.

- [ ] **Step 5: Run the whole Java build**

```bash
cd java && mvn -q test
```

Expected: PASS. `DdgInterCfgArtifactBuilder:99` calls `build(ddgNodes, ddgEdges, calls)` and is the only production caller; its signature is unchanged, so nothing else needs editing. If another module fails to compile, a caller of a deleted overload survived — find it rather than restoring the overload.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/InterProcEdgeBuilder.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/InterProcEdgeBuilderTest.java
git diff --cached --name-only
git commit -F - <<'MSG'
perf(bytecode-analysis): group LOCAL edges by target for reaching-def lookup

findReachingDefId scanned the whole global edge list for every argument at
every call site -- the largest single share of the profile. The edges are now
grouped by target once per build.

The LocalEdge check stays inside the method. Grouping is a lookup, not a
semantic filter, and findReachingDef_skipsNonLocalEdges must keep failing for
a heap edge passed directly. A dangling edge whose source is absent from nodes
is still skipped, now with a test that says so.
MSG
```

---

### Task 4: Prove it on real pipeline output, and say so in the docs

Unit tests use hand-written nodes. A tool tested only against hand-written inputs is untested against reality, so the no-duplicates invariant has to hold on a genuine `buildcg → calltree → ddg-inter-cfg → ddg-slice` run.

**Files:**
- Modify: `test-fixtures/tests/test_ddg_inter_cfg.sh`
- Modify: `test-fixtures/tests/test_ddg_slice.sh`
- Modify: `docs/tools/ddg-inter-cfg.md`

**Interfaces:**
- Consumes from Task 2: the no-duplicate-edge behaviour of `build`.
- Produces: nothing for later tasks.

`test-fixtures/src/com/example/app/BwTwoSites.java` already holds a caller invoking one callee from two statements; on the pre-Task-2 tree, a run rooted at `BwTwoSites#twice` emits 18 edges of which 14 are distinct — 4 duplicate `CONST_PARAM` entries. That is the fixture to assert on. No new fixture is needed.

- [ ] **Step 1: Add the artifact assertion**

Append to `test-fixtures/tests/test_ddg_inter_cfg.sh`, after the existing assertions:

```bash
echo "ddg-inter-cfg emits each edge once, over a caller with two call sites"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.BwTwoSites#twice \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/two-sites-ddg.json"

# Both call sites must survive as distinct edges -- a dedup that collapsed them would pass a
# bare "no duplicates" check while losing a call site.
assert_json_contains "$OUT/two-sites-ddg.json" \
  '[.ddg.edges[] | select(.edge_info.kind == "CONST_PARAM")] | length == 2' \
  "one CONST_PARAM edge per call site, not per call-tree edge"

assert_json_contains "$OUT/two-sites-ddg.json" \
  '(.ddg.edges | length) as $n | (.ddg.edges | unique | length) as $d
   | "\($n - $d) duplicate / \($n) checked" == "0 duplicate / \($n) checked"' \
  "no duplicate edges, out of every edge in the artifact"
```

The second assertion compares a rendered string rather than two numbers so that the population appears in the failure message: `0 duplicate / 18 checked` is a result, `0 duplicate` is not.

- [ ] **Step 2: Run the E2E test and watch the new assertions fail**

```bash
bash test-fixtures/tests/test_ddg_inter_cfg.sh 2>&1 | tail -20
```

Expected: the two new assertions FAIL on a pre-Task-2 tree — `4` CONST_PARAM edges where 2 are expected, and `4 duplicate / 18 checked`. Both values were observed by running these exact jq filters against the current tree. On a tree that already has Tasks 1–3, they PASS; in that case confirm they can fail by checking out `InterProcEdgeBuilder.java` from before Task 2, re-running, and restoring it. A gate never seen failing is not a gate.

- [ ] **Step 3: Add the slice assertion**

Append to `test-fixtures/tests/test_ddg_slice.sh`:

```bash
echo "a slice over a caller with two call sites carries no duplicate edges"

$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from com.example.app.BwTwoSites#twice \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/two-sites-slice-input.json"

$B ddg-slice \
  --input "$OUT/two-sites-slice-input.json" \
  --method "<com.example.app.BwTwoSites: java.lang.String twice(boolean)>" \
  --local-var '$stack4' \
  2>/dev/null > "$OUT/two-sites-slice.json"

# DdgSliceBuilder appends every incoming edge unconditionally, so a duplicate in the artifact
# becomes a duplicate here. This asserts the fix at the consumer, where it is visible to a user.
assert_json_contains "$OUT/two-sites-slice.json" \
  '(.edges | length) as $n | (.edges | unique | length) as $d
   | "\($n - $d) duplicate / \($n) checked" == "0 duplicate / \($n) checked"' \
  "slice edges are distinct, out of every edge in the slice"
```

- [ ] **Step 4: Run it and watch the new assertion fail**

```bash
bash test-fixtures/tests/test_ddg_slice.sh 2>&1 | tail -20
```

Expected on a pre-Task-2 tree: FAIL — `4 duplicate / 12 checked`. Post-fix: PASS at `0 duplicate / 8 checked`. `$stack4` is the local the first `ASSIGN_INVOKE` assigns, so the backward slice walks the RETURN edges, which is exactly where the duplicates were. The 12 proves the slice is not empty: a zero-edge slice would satisfy the duplicate assertion vacuously, which is the failure mode this seed choice avoids. If the slice does come back empty, list the method's real locals with `jq -r '.ddg.nodes[] | select(.method | contains("BwTwoSites")) | "\(.stmt_id) \(.kind) \(.stmt)"' "$OUT/two-sites-slice-input.json"` and pick one it defines.

- [ ] **Step 5: Run the whole E2E suite**

```bash
bash test-fixtures/run-e2e.sh 2>&1 | tail -15
```

Expected: PASS, every test. `test_const_param_slice.sh:23` asserts an exact `CONST_PARAM ... length == 2`; that fixture has no multi-call-site pair and emits no duplicates today, so the count is unaffected. If it fails, the dedup collapsed two genuinely distinct edges — a finding, not a test to relax.

- [ ] **Step 6: Update the tool documentation**

In `docs/tools/ddg-inter-cfg.md`, add to the section describing DDG edges:

```markdown
### Edge identity

An inter-procedural edge (`PARAM`, `CONST_PARAM`, `RETURN`) is a fact about a
`(caller, callee)` pair. `calltree` emits one call edge per invoke statement, so the
same pair arrives several times; each distinct edge is still emitted exactly once, and a
caller that invokes one callee from three statements yields three call-site edges, not nine.

Call sites are matched by **sub-signature** — method name and parameter types, without the
declaring class — because the calltree may name a declared interface method while the DDG
records the resolved implementation. Two callees sharing a sub-signature therefore match
each other's call sites; that looseness is what makes interface dispatch resolve.
```

- [ ] **Step 7: Commit**

```bash
git add test-fixtures/tests/test_ddg_inter_cfg.sh test-fixtures/tests/test_ddg_slice.sh \
        docs/tools/ddg-inter-cfg.md
git diff --cached --name-only
git commit -F - <<'MSG'
test(e2e),docs: each DDG edge appears once on real pipeline output

The unit tests use hand-written nodes. These assertions run the real
buildcg -> calltree -> ddg-inter-cfg -> ddg-slice pipeline over an existing
fixture whose caller invokes one callee from two statements, which emitted 4
duplicate edges of 18 before the fix.

Both assertions print the population beside the count -- "0 duplicate / 18
checked" -- and one of them pins the call-site count at 2, so a dedup that
collapsed two distinct call sites would fail rather than pass.
MSG
```

---

## Self-Review

**1. Spec coverage.** Every section maps to a task: the `Index`'s five maps → Tasks 1 and 3; pairs and the set → Task 2; `findReachingDefId` → Task 3; public surface shrinking → Task 1; the `instanceof LocalEdge` decision → Task 3's preamble; E2E and docs → Task 4. The spec's four units are these four tasks. Nothing in the spec's **Not in scope** section appears in any task.

**2. Placeholder scan.** No "TBD", no "handle edge cases", no "similar to Task N". Every code step carries the code; every run step carries a command and an Expected line with observed values where they were measured.

**3. Type consistency.** `Index`, `index`, `CallPair`, `pairs`, `paramEdges`, `returnEdges`, `byTarget`, `findReachingDefId` and `CountingBuilder` are spelled identically everywhere they appear. `paramEdges`'s second parameter is `List<DdgEdge>` in Tasks 1–2 and becomes `Map<String, List<DdgEdge>>` in Task 3 — stated in Task 3's Interfaces block, which is where the change lands.

**4. Review Focus.** All five have a test: #2 and #3 in Task 1 Step 7, #1 and #4 in Task 2 Step 6, #5 in Task 3 Step 1.

**Measured values in this plan**, all taken on the pre-task tree: 40 → 400 sub-signature calls for 1 → 10 call edges (delta 360); `BwTwoSites#twice` gives `4 duplicate / 18 checked` in the artifact, 4 CONST_PARAM entries where 2 are distinct, and `4 duplicate / 12 checked` in a slice seeded on `$stack4`; 47.2s → 0.06s and 64,343 → 34,262 edges on a 4,699-method scale model. An Expected line that disagrees with the tree in front of you is a finding about the plan, not something to work around.
