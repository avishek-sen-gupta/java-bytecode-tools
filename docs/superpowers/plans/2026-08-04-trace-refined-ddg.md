# Trace-Refined DDG Implementation Plan

> **STATUS: INCOMPLETE AND LIKELY SUPERSEDED — do not execute as-is.**
>
> **Superseded by** [`galette-experiment/`](../../../galette-experiment/README.md), which answers
> the same question — which source variables determined a sink variable — at runtime, exactly,
> through arrays, fields, calls and the JDK, with no static analysis and no statement-to-event
> mapping. It was built and validated after this plan was written.
>
> This plan remains relevant for one thing only: taint labels give the **set** of contributing
> variables, not the **path**. If the route matters (the value reached the sink via `buf[2]` at
> line 21 *because of* the store at line 19), this plan is still the way to get it.
>
> **Three steps are incomplete and violate the no-placeholders rule.** They were found by
> self-review and not fixed before the approach changed:
> - **Task 3, Step 1** — the test body is a prose comment, not code.
> - **Task 5, Step 3** — says "follow the existing compilation invocation" without giving the command.
> - **Task 6, Step 4** — describes `trace_refine.py` in bullets instead of showing the implementation.
>
> **One factual error:** Task 3 assumes `DdgInterCfgArtifactBuilder` has a three-argument
> constructor. It also has a one-argument convenience constructor
> (`new DdgInterCfgArtifactBuilder(tracer)`) used throughout `DdgInterCfgArtifactBuilderTest`,
> which Task 3's wiring does not account for.
>
> Fix all four before executing.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill the array-dataflow hole in the DDG statically, then refine both array and field edges with a runtime trace so a backward slice from a sink variable reaches its true source through array cells and fields.

**Architecture:** `ddg-inter-cfg` gains an `ARRAY` edge kind and a conservative `ArrayDepEnricher`, mirroring the existing `FieldDepEnricher`. The `logging-agent` gains a heap-probe mode emitting array and field read/write events with concrete object identities. A Python `trace-refine` pass joins the trace to the artifact by last-write-wins, emitting exact `ARRAY` edges and pruning may-alias `HEAP` edges. `ddg-slice` and `ddg-format` consume the refined artifact unchanged.

**Tech Stack:** Java 21, SootUp 2.0.0, ASM 9.10.1, Maven, JUnit 5, Python 3.13, uv, pytest.

**Spec:** [docs/superpowers/specs/2026-08-04-trace-refined-ddg-design.md](../specs/2026-08-04-trace-refined-ddg-design.md)

## Global Constraints

- Java 21, `maven.compiler.source`/`target` = 21. Formatter: google-java-format.
- Python 3.13+, Black. No `Optional`, no `X | None`, no bare `None` checks — null object pattern.
- `StrEnum` is banned. Use `Enum` and convert explicitly at serialisation boundaries.
- No static methods in Java — instance methods and dependency injection only.
- Jackson `ObjectMapper` is SNAKE_CASE: artifact JSON fields are `stmt_id`, `edge_info`, `element_type`.
- Never `--no-verify`. A cross-language schema change must land as one commit.
- Immutable data by default. Enrichers return new graphs; input graphs are never mutated.

## Scope decisions carried from the design discussion

Two deliberate reductions against the spec, agreed after it was written. The spec is immutable, so they are recorded here.

1. **Option A (reflecting SootUp's private `AsmMethodSource.insnToStmt`) is dropped.** The
   statement-to-event mapping is approximate: Option B, deterministic semantic matching, with
   Option C (LLM disambiguation) left unbuilt. Consequences:
   - Agent probes emit **no bytecode instruction ordinal**. The `InsnList`-counting convention in
     the spec's "Instruction ordinal convention" section does not apply and no task implements it.
   - Ambiguity detection is now the only line of defence and is therefore load-bearing, not a
     nicety. It is implemented in Task 6 and *proven to fire* in Task 7.
2. **Only join operations 1 and 2 are in scope** — fill the array hole, and prune HEAP edges.
   Operations 3 (prune unexecuted statements) and 4 (resolve dispatch), and Level 2 local probes,
   are deferred to a later plan. This plan delivers exact heap provenance at statement granularity.

The shadow-stack oracle is *not* built. The gate for this plan is hand-computed ground truth over
a deliberately small fixture, plus negative controls, plus an observed-firing ambiguity detector.

## File Structure

**Java — model (`java/bytecode-model`)**
- Create `src/main/java/org/mojo/tools/bytecode/artifact/ArrayEdge.java` — the `ARRAY` edge kind.
- Modify `src/main/java/org/mojo/tools/bytecode/artifact/EdgeInfo.java` — register the subtype.
- Modify `src/test/java/org/mojo/tools/bytecode/artifact/ArtifactSerializationTest.java`.

**Java — analysis (`java/bytecode-analysis`)**
- Create `src/main/java/org/mojo/tools/bytecode/ArrayDepEnricher.java` — conservative static pairing.
- Modify `src/main/java/org/mojo/tools/bytecode/DdgInterCfgArtifactBuilder.java` — wire it in.
- Create `src/test/java/org/mojo/tools/bytecode/ArrayDepEnricherTest.java`.

**Java — CLI (`java/bytecode-cli`)**
- Modify `src/main/java/org/mojo/tools/bytecode/cli/DdgInterCfgCommand.java`.

**Java — agent (`logging-agent`)**
- Modify `src/main/java/tools/bytecode/agent/LoggingAgent.java` — Mode 7 heap probes.
- Create `src/test/java/tools/bytecode/agent/HeapProbeTest.java`.

**Fixture**
- Create `test-fixtures/src/com/example/app/ProvenanceSubject.java`.
- Create `test-fixtures/tests/com/example/app/ProvenanceSubjectTest.java`.

**Python (`python/org/mojo/tools`)**
- Create `trace_refine.py` — the refinement pass.
- Create `trace_refine_types.py` — TypedDicts and the `OpKind` enum.
- Create `python/tests/test_trace_refine.py`.
- Modify `python/pyproject.toml` — `trace-refine` entry point.

**Docs**
- Modify `docs/tools/ddg-inter-cfg.md`, `docs/tools/ddg-slice.md` — `ARRAY` edge kind.
- Create `docs/tools/trace-refine.md`.
- Modify `README.md` — tool table row.

---

### Task 1: `ARRAY` edge kind in the artifact model

**Files:**
- Create: `java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/ArrayEdge.java`
- Modify: `java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/EdgeInfo.java`
- Test: `java/bytecode-model/src/test/java/org/mojo/tools/bytecode/artifact/ArtifactSerializationTest.java`

**Interfaces:**
- Consumes: `EdgeInfo` (sealed interface, `String kindName()`), `DdgEdge(String from, String to, EdgeInfo edgeInfo)`.
- Produces: `ArrayEdge(String elementType)` with `kindName() == "ARRAY"`, serialising as
  `{"kind":"ARRAY","element_type":"int"}`. Used by Tasks 2, 3, 6, 7.

- [ ] **Step 1: Write the failing test**

Append to `ArtifactSerializationTest.java`:

```java
  @Test
  void arrayEdgeRoundTripsWithElementType() throws Exception {
    DdgEdge arrayEdge = new DdgEdge("a#s0", "a#s1", new ArrayEdge("int"));
    ObjectMapper mapper = ArtifactObjectMapper.create();

    String json = mapper.writeValueAsString(arrayEdge);
    DdgEdge deserialized = mapper.readValue(json, DdgEdge.class);

    assertTrue(json.contains("\"kind\":\"ARRAY\""), "edge_info must carry kind=ARRAY, was: " + json);
    assertTrue(
        json.contains("\"element_type\":\"int\""),
        "edge_info must carry element_type in snake_case, was: " + json);
    assertInstanceOf(ArrayEdge.class, deserialized.edgeInfo());
    assertEquals("int", ((ArrayEdge) deserialized.edgeInfo()).elementType());
    assertEquals("ARRAY", deserialized.edgeInfo().kindName());
  }
```

If the existing test file constructs its `ObjectMapper` differently, match whatever the
neighbouring tests in that file already do rather than introducing `ArtifactObjectMapper`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-model test -Dtest=ArtifactSerializationTest`
Expected: FAIL — compilation error, `ArrayEdge` cannot be resolved.

- [ ] **Step 3: Create `ArrayEdge`**

```java
package org.mojo.tools.bytecode.artifact;

public record ArrayEdge(String elementType) implements EdgeInfo {
  @Override
  public String kindName() {
    return "ARRAY";
  }
}
```

- [ ] **Step 4: Register the subtype in `EdgeInfo`**

```java
package org.mojo.tools.bytecode.artifact;

import com.fasterxml.jackson.annotation.JsonSubTypes;
import com.fasterxml.jackson.annotation.JsonTypeInfo;

@JsonTypeInfo(use = JsonTypeInfo.Id.NAME, property = "kind")
@JsonSubTypes({
  @JsonSubTypes.Type(value = LocalEdge.class, name = "LOCAL"),
  @JsonSubTypes.Type(value = HeapEdge.class, name = "HEAP"),
  @JsonSubTypes.Type(value = ParamEdge.class, name = "PARAM"),
  @JsonSubTypes.Type(value = ReturnEdge.class, name = "RETURN"),
  @JsonSubTypes.Type(value = ArrayEdge.class, name = "ARRAY")
})
public sealed interface EdgeInfo permits LocalEdge, HeapEdge, ParamEdge, ReturnEdge, ArrayEdge {
  String kindName();
}
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd java && mvn -q -pl bytecode-model test -Dtest=ArtifactSerializationTest`
Expected: PASS, all tests in the class green.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/ArrayEdge.java \
        java/bytecode-model/src/main/java/org/mojo/tools/bytecode/artifact/EdgeInfo.java \
        java/bytecode-model/src/test/java/org/mojo/tools/bytecode/artifact/ArtifactSerializationTest.java
git commit -m "feat(ddg): add ARRAY edge kind to the artifact model"
```

---

### Task 2: `ArrayDepEnricher` — conservative static array dataflow

**Why this exists:** `DdgInterCfgMethodGraphBuilder:114` derives LOCAL edges from SootUp's
`ReachingDefs`, which tracks definitions of Jimple **locals**. An array store `arr[i] = x` defines
no local, so it generates no definition and no edge. This enricher supplies the missing
store→load pairing.

It must be an **additive post-pass**, not a change to `ReachingDefs`. Array stores require
gen-without-kill (a weak update): making `arr[i] = x` an ordinary def of `arr` would *kill* the
earlier `arr[0] = a`, so `y = arr[0]` after `arr[1] = b` would trace only to `b` and silently lose
`a`. A post-pass has no kill semantics to get wrong.

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ArrayDepEnricher.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ArrayDepEnricherTest.java`

**Interfaces:**
- Consumes: `ArrayEdge` (Task 1); `FieldDepEnricher.AliasCheck`
  (`boolean test(SootMethod, Local, SootMethod, Local)`); `DdgGraph`, `DdgNode`, `DdgEdge`.
- Produces: `ArrayDepEnricher(FieldDepEnricher.AliasCheck, Function<String, SootMethod>)` with
  `DdgGraph enrich(DdgGraph ddg, Set<String> inScopeMethodSigs)`. Used by Task 3.

`FieldDepEnricher.AliasCheck` is reused deliberately rather than duplicated or extracted — the
existing type already expresses exactly this contract, and extracting it would be unrelated
refactoring.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.artifact.*;

class ArrayDepEnricherTest {

  private static final String METHOD_A = "<com.example.A: void fill()>";

  private static DdgNode node(String methodSig, String localId, String stmt) {
    return new DdgNode(
        methodSig + "#" + localId, methodSig, localId, stmt, -1, StmtKind.ASSIGN,
        Map.of(), null, null, null, null);
  }

  @Test
  void pairsArrayStoreWithArrayLoadAsArrayEdge() {
    DdgNode store = node(METHOD_A, "s0", "buf[i] = x");
    DdgNode load = node(METHOD_A, "s1", "y = buf[j]");

    DdgGraph ddg = new DdgGraph(List.of(store, load), List.of());
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertEquals(1, enriched.edges().size());
    DdgEdge edge = enriched.edges().get(0);
    assertEquals(METHOD_A + "#s0", edge.from());
    assertEquals(METHOD_A + "#s1", edge.to());
    assertInstanceOf(ArrayEdge.class, edge.edgeInfo());
  }

  @Test
  void storesDoNotKillEarlierStores() {
    DdgNode storeA = node(METHOD_A, "s0", "buf[i] = a");
    DdgNode storeB = node(METHOD_A, "s1", "buf[j] = b");
    DdgNode load = node(METHOD_A, "s2", "y = buf[k]");

    DdgGraph ddg = new DdgGraph(List.of(storeA, storeB, load), List.of());
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertEquals(
        2,
        enriched.edges().size(),
        "both stores must reach the load — a store must not kill an earlier store");
    assertTrue(
        enriched.edges().stream().anyMatch(e -> e.from().equals(METHOD_A + "#s0")),
        "the earlier store must still reach the load");
  }

  @Test
  void noEdgeWhenAliasCheckReturnsFalse() {
    DdgNode store = node(METHOD_A, "s0", "buf[i] = x");
    DdgNode load = node(METHOD_A, "s1", "y = buf[j]");

    DdgGraph ddg = new DdgGraph(List.of(store, load), List.of());
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> false, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertTrue(enriched.edges().isEmpty(), "no array edge expected when alias check returns false");
  }

  @Test
  void outOfScopeStoreExcluded() {
    DdgNode store = node("<com.example.B: void other()>", "s0", "buf[i] = x");
    DdgNode load = node(METHOD_A, "s1", "y = buf[j]");

    DdgGraph ddg = new DdgGraph(List.of(store, load), List.of());
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertTrue(enriched.edges().isEmpty(), "store outside the in-scope set must be excluded");
  }

  @Test
  void nonArrayStatementsAreIgnored() {
    DdgNode plain = node(METHOD_A, "s0", "x = y + 1");
    DdgNode fieldWrite = node(METHOD_A, "s1", "r0.<com.example.A: int count> = delta");

    DdgGraph ddg = new DdgGraph(List.of(plain, fieldWrite), List.of());
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertTrue(enriched.edges().isEmpty(), "non-array statements must produce no array edges");
  }

  @Test
  void existingEdgesArePreservedAndInputNotMutated() {
    DdgNode store = node(METHOD_A, "s0", "buf[i] = x");
    DdgNode load = node(METHOD_A, "s1", "y = buf[j]");
    DdgEdge existing = new DdgEdge(METHOD_A + "#s0", METHOD_A + "#s9", new LocalEdge());

    DdgGraph ddg = new DdgGraph(List.of(store, load), List.of(existing));
    ArrayDepEnricher enricher = new ArrayDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertEquals(2, enriched.edges().size());
    assertTrue(enriched.edges().contains(existing), "existing edge must be preserved");
    assertEquals(1, ddg.edges().size(), "input graph must not be mutated");
  }
}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=ArrayDepEnricherTest`
Expected: FAIL — compilation error, `ArrayDepEnricher` cannot be resolved.

- [ ] **Step 3: Implement `ArrayDepEnricher`**

```java
package org.mojo.tools.bytecode;

import java.util.List;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.artifact.ArrayEdge;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgGraph;
import org.mojo.tools.bytecode.artifact.DdgNode;
import sootup.core.jimple.basic.Local;
import sootup.core.model.SootMethod;
import sootup.core.types.ArrayType;
import sootup.core.types.Type;

/**
 * Pairs Jimple array stores with array loads, producing ARRAY edges.
 *
 * <p>SootUp's ReachingDefs tracks definitions of locals. {@code arr[i] = x} defines no local, so
 * the array store/load relation is invisible to it. This runs as an additive post-pass: array
 * stores need gen-without-kill, which a reaching-definitions lattice cannot express.
 */
public class ArrayDepEnricher {

  // Store: "buf[i] = x"
  private static final Pattern ARRAY_WRITE = Pattern.compile("^([\\w$]+)\\[([\\w$]+)\\] = (.+)$");

  // Load: "y = buf[j]"
  private static final Pattern ARRAY_READ = Pattern.compile("^([\\w$]+) = ([\\w$]+)\\[([\\w$]+)\\]$");

  private final FieldDepEnricher.AliasCheck aliasCheck;
  private final Function<String, SootMethod> methodLookup;

  public ArrayDepEnricher(
      FieldDepEnricher.AliasCheck aliasCheck, Function<String, SootMethod> methodLookup) {
    this.aliasCheck = aliasCheck;
    this.methodLookup = methodLookup;
  }

  public DdgGraph enrich(DdgGraph ddg, Set<String> inScopeMethodSigs) {
    List<DdgEdge> arrayEdges =
        ddg.nodes().stream()
            .filter(readNode -> inScopeMethodSigs.contains(readNode.method()))
            .flatMap(readNode -> matchArrayRead(readNode, ddg, inScopeMethodSigs))
            .toList();

    List<DdgEdge> allEdges = Stream.concat(ddg.edges().stream(), arrayEdges.stream()).toList();
    return new DdgGraph(ddg.nodes(), allEdges);
  }

  private Stream<DdgEdge> matchArrayRead(
      DdgNode readNode, DdgGraph ddg, Set<String> inScopeMethodSigs) {
    Matcher readMatcher = ARRAY_READ.matcher(readNode.stmt());
    if (!readMatcher.matches()) return Stream.empty();

    SootMethod readMethod = methodLookup.apply(readNode.method());
    Local readArray = resolveLocal(readMethod, readMatcher.group(2));
    String readElementType = elementTypeOf(readArray);

    return ddg.nodes().stream()
        .filter(writeNode -> inScopeMethodSigs.contains(writeNode.method()))
        .flatMap(
            writeNode -> {
              Matcher writeMatcher = ARRAY_WRITE.matcher(writeNode.stmt());
              if (!writeMatcher.matches()) return Stream.empty();

              SootMethod writeMethod = methodLookup.apply(writeNode.method());
              Local writeArray = resolveLocal(writeMethod, writeMatcher.group(1));
              String writeElementType = elementTypeOf(writeArray);

              if (!writeElementType.equals(readElementType)) return Stream.empty();
              if (!aliasCheck.test(writeMethod, writeArray, readMethod, readArray))
                return Stream.empty();

              return Stream.of(
                  new DdgEdge(writeNode.id(), readNode.id(), new ArrayEdge(readElementType)));
            });
  }

  /**
   * Element type of an array-typed local, or "" when the local or its type cannot be resolved.
   * Two unresolvable locals compare equal, which keeps the enricher conservative rather than
   * silently dropping pairs when no method lookup is available.
   */
  private static String elementTypeOf(Local local) {
    if (local == null) return "";
    Type type = local.getType();
    if (!(type instanceof ArrayType arrayType)) return "";
    return arrayType.getBaseType().toString();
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

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=ArrayDepEnricherTest`
Expected: PASS, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ArrayDepEnricher.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ArrayDepEnricherTest.java
git commit -m "feat(ddg): pair array stores with loads via ArrayDepEnricher"
```

---

### Task 3: Wire `ArrayDepEnricher` into `ddg-inter-cfg`

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/DdgInterCfgArtifactBuilder.java:25-31,104`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DdgInterCfgCommand.java:45-64`
- Modify: `docs/tools/ddg-inter-cfg.md`, `docs/tools/ddg-slice.md`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/DdgInterCfgArtifactBuilderTest.java`

**Interfaces:**
- Consumes: `ArrayDepEnricher` (Task 2).
- Produces: `DdgInterCfgArtifactBuilder(BytecodeTracer, FieldDepEnricher, ArrayDepEnricher, ReflectiveTypeResolver)` — a fourth constructor parameter, inserted after `FieldDepEnricher`. Artifacts may now contain `ARRAY` edges, consumed by Tasks 6 and 7.

`ARRAY` edges are gated on `--unbounded`, exactly like `HEAP`. Both are conservative may-alias
approximations, so they belong behind the same flag.

- [ ] **Step 1: Write the failing test**

Add to `DdgInterCfgArtifactBuilderTest.java`, matching how existing tests in that file construct
the builder:

```java
  @Test
  void arrayEdgesAppearWhenArrayEnricherProvided() {
    // Construct the builder with an ArrayDepEnricher whose AliasCheck always returns true,
    // exactly as the existing FieldDepEnricher tests in this file do, and assert that an
    // artifact built over a fixture containing an array store and load carries an ARRAY edge.
    // Follow the existing tests' fixture-loading and assertion style verbatim.
  }
```

Replace the comment with a concrete test written in the style of the neighbouring tests in that
file — read them first. The assertion must be:

```java
    assertTrue(
        artifact.ddg().edges().stream().anyMatch(e -> e.edgeInfo() instanceof ArrayEdge),
        "artifact must contain at least one ARRAY edge");
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-analysis test -Dtest=DdgInterCfgArtifactBuilderTest`
Expected: FAIL — constructor arity mismatch, or no `ARRAY` edge present.

- [ ] **Step 3: Add the field and constructor parameter to the builder**

In `DdgInterCfgArtifactBuilder.java`, alongside the existing `enricher` field:

```java
  private final ArrayDepEnricher arrayEnricher;
```

Extend the constructor to accept it after `FieldDepEnricher enricher`, assigning
`this.arrayEnricher = arrayEnricher;`.

- [ ] **Step 4: Apply it in `build`**

Replace line 104's single enrichment with a chained one:

```java
    DdgGraph fieldEnriched = enricher != null ? enricher.enrich(rawDdg, inScopeMethodSigs) : rawDdg;
    DdgGraph enrichedDdg =
        arrayEnricher != null
            ? arrayEnricher.enrich(fieldEnriched, inScopeMethodSigs)
            : fieldEnriched;
```

The `!= null` guards match the existing style in this file, where a null enricher means the
bounded mode. Do not introduce a different convention here.

- [ ] **Step 5: Wire the CLI**

In `DdgInterCfgCommand.java`, mirror `buildEnricher`:

```java
  private ArrayDepEnricher buildArrayEnricher(BytecodeTracer tracer) {
    if (!unbounded) {
      return null;
    }
    return new ArrayDepEnricher((mA, lA, mB, lB) -> true, tracer::resolveMethod);
  }
```

and pass it: `new DdgInterCfgArtifactBuilder(tracer, enricher, buildArrayEnricher(tracer), typeResolver)`.

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd java && mvn -q test`
Expected: PASS — the whole Java suite, since the constructor signature changed.

- [ ] **Step 7: Update the docs**

In `docs/tools/ddg-inter-cfg.md`, add to the edge-kinds table:

```markdown
| `ARRAY` | Array store/load pair on an array-typed local (requires `--unbounded`) |
```

and extend the `--unbounded` option description to read: "Add HEAP edges for field read/write
pairs and ARRAY edges for array store/load pairs (conservative may-alias)."

Add the same `ARRAY` row to the edge-kinds table in `docs/tools/ddg-slice.md`.

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-analysis java/bytecode-cli docs/tools/ddg-inter-cfg.md docs/tools/ddg-slice.md
git commit -m "feat(ddg): emit ARRAY edges from ddg-inter-cfg under --unbounded"
```

---

### Task 4: Heap probes in the logging agent (Mode 7)

**Files:**
- Modify: `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Test: `logging-agent/src/test/java/tools/bytecode/agent/HeapProbeTest.java`

**Interfaces:**
- Consumes: existing `LoggingAgent` infrastructure — `out()`, `JsonEvent`, `guarded(Runnable)`, `LoggingMethodVisitor`, `TracePatterns`.
- Produces: NDJSON events consumed by Task 6:

```json
{"t":"aput","cls":"com.example.app.ProvenanceSubject","m":"run","l":21,"seq":42,"arr":7,"idx":2,"et":"int"}
{"t":"aget","cls":"com.example.app.ProvenanceSubject","m":"run","l":24,"seq":51,"arr":7,"idx":2,"et":"int"}
{"t":"fput","cls":"com.example.app.ProvenanceSubject","m":"run","l":25,"seq":55,"obj":3,"f":"<com.example.app.ProvenanceSubject: int stashed>"}
{"t":"fget","cls":"com.example.app.ProvenanceSubject","m":"run","l":26,"seq":58,"obj":3,"f":"<com.example.app.ProvenanceSubject: int stashed>"}
```

Enabled by `-Dlogging.agent.heap=true`. `seq` is a monotonically increasing global counter —
last-write-wins in Task 6 depends on it. `obj` is `0` for statics and null receivers.

**Element type normalisation.** The element type must be derivable from the opcode alone, because
`AASTORE` does not reveal whether the array is `String[]` or `Object[]`. Both sides normalise to
one of: `int`, `long`, `float`, `double`, `byte`, `char`, `short`, `ref`. `BASTORE`/`BALOAD` are
`byte` (the JVM uses them for `boolean[]` too, so Task 6 maps Jimple `boolean` to `byte`), and
`AASTORE`/`AALOAD` are `ref` (Task 6 maps every non-primitive Jimple element type to `ref`).

- [ ] **Step 1: Write the failing test**

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;

class HeapProbeTest {

  @Test
  void arrayStoreAndLoadEventsCarryIdentityIndexAndElementType() {
    System.setProperty("logging.agent.heap", "true");
    System.setProperty("logging.agent.json", "true");
    PrintStream original = System.err;
    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
    try {
      int[] buf = new int[4];
      LoggingAgent.logArrayStore(buf, 2, "com.example.C::m", 21, "int");
      LoggingAgent.logArrayLoad(buf, 2, "com.example.C::m", 24, "int");
    } finally {
      System.setErr(original);
      System.clearProperty("logging.agent.heap");
      System.clearProperty("logging.agent.json");
    }

    String out = captured.toString(StandardCharsets.UTF_8);
    assertTrue(out.contains("\"t\":\"aput\""), "expected an aput event, got: " + out);
    assertTrue(out.contains("\"t\":\"aget\""), "expected an aget event, got: " + out);
    assertTrue(out.contains("\"idx\":2"), "expected the concrete index, got: " + out);
    assertTrue(out.contains("\"et\":\"int\""), "expected the element type, got: " + out);
  }

  @Test
  void sameArrayGetsSameIdentityAndDifferentArraysDiffer() {
    int[] first = new int[2];
    int[] second = new int[2];

    int idA = LoggingAgent.objectId(first);
    int idB = LoggingAgent.objectId(first);
    int idC = LoggingAgent.objectId(second);

    assertEquals(idA, idB, "the same array must map to a stable id");
    assertNotEquals(idA, idC, "distinct arrays must map to distinct ids");
    assertEquals(0, LoggingAgent.objectId(null), "null must map to id 0");
  }

  @Test
  void sequenceNumbersAreStrictlyIncreasing() {
    System.setProperty("logging.agent.heap", "true");
    System.setProperty("logging.agent.json", "true");
    PrintStream original = System.err;
    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
    try {
      int[] buf = new int[2];
      LoggingAgent.logArrayStore(buf, 0, "com.example.C::m", 1, "int");
      LoggingAgent.logArrayStore(buf, 1, "com.example.C::m", 2, "int");
    } finally {
      System.setErr(original);
      System.clearProperty("logging.agent.heap");
      System.clearProperty("logging.agent.json");
    }

    String out = captured.toString(StandardCharsets.UTF_8);
    java.util.List<Integer> seqs =
        java.util.regex.Pattern.compile("\"seq\":(\\d+)")
            .matcher(out)
            .results()
            .map(r -> Integer.parseInt(r.group(1)))
            .toList();
    assertEquals(2, seqs.size(), "expected two events, got: " + out);
    assertTrue(seqs.get(1) > seqs.get(0), "seq must strictly increase, got: " + seqs);
  }
}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd logging-agent && mvn -q test -Dtest=HeapProbeTest`
Expected: FAIL — `logArrayStore`, `logArrayLoad`, `objectId` cannot be resolved.

- [ ] **Step 3: Add the runtime probe methods**

Add to `LoggingAgent`, alongside the existing property keys and log methods:

```java
    private static final String PROP_HEAP = "logging.agent.heap";

    private static final String T_APUT = "aput";
    private static final String T_AGET = "aget";
    private static final String T_FPUT = "fput";
    private static final String T_FGET = "fget";

    private static final String F_SEQ = "seq";
    private static final String F_ARR = "arr";
    private static final String F_IDX = "idx";
    private static final String F_OBJ = "obj";
    private static final String F_ET  = "et";
    private static final String F_F   = "f";

    /** Identity table: object -> stable small id. Retains its keys; acceptable for an analysis run. */
    private static final Map<Object, Integer> OBJECT_IDS =
            java.util.Collections.synchronizedMap(new java.util.IdentityHashMap<>());
    private static final java.util.concurrent.atomic.AtomicInteger NEXT_OBJECT_ID =
            new java.util.concurrent.atomic.AtomicInteger(1);

    /** Global event ordering. Last-write-wins joins depend on this being monotonic. */
    private static final java.util.concurrent.atomic.AtomicLong SEQ =
            new java.util.concurrent.atomic.AtomicLong();

    /**
     * Stable identity for an object. Deliberately not identityHashCode, which collides and is
     * overridden in ways that break identity. 0 is reserved for null and for static fields.
     */
    static int objectId(Object o) {
        if (o == null) return 0;
        return OBJECT_IDS.computeIfAbsent(o, k -> NEXT_OBJECT_ID.getAndIncrement());
    }

    private static boolean isHeapEnabled() { return Boolean.getBoolean(PROP_HEAP); }

    public static void logArrayStore(Object array, int index, String location, int line, String elemType) {
        emitArrayEvent(T_APUT, array, index, location, line, elemType);
    }

    public static void logArrayLoad(Object array, int index, String location, int line, String elemType) {
        emitArrayEvent(T_AGET, array, index, location, line, elemType);
    }

    private static void emitArrayEvent(String type, Object array, int index,
                                       String location, int line, String elemType) {
        if (!isHeapEnabled()) return;
        guarded(() -> jsonEvent(type, location, line)
                .num(F_SEQ, (int) SEQ.getAndIncrement())
                .num(F_ARR, objectId(array))
                .num(F_IDX, index)
                .str(F_ET, elemType)
                .emit());
    }

    public static void logFieldStore(Object receiver, String location, int line, String fieldSig) {
        emitFieldEvent(T_FPUT, receiver, location, line, fieldSig);
    }

    public static void logFieldLoad(Object receiver, String location, int line, String fieldSig) {
        emitFieldEvent(T_FGET, receiver, location, line, fieldSig);
    }

    private static void emitFieldEvent(String type, Object receiver,
                                       String location, int line, String fieldSig) {
        if (!isHeapEnabled()) return;
        guarded(() -> jsonEvent(type, location, line)
                .num(F_SEQ, (int) SEQ.getAndIncrement())
                .num(F_OBJ, objectId(receiver))
                .str(F_F, fieldSig)
                .emit());
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd logging-agent && mvn -q test -Dtest=HeapProbeTest`
Expected: PASS, 3 tests.

- [ ] **Step 5: Commit the runtime half**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/HeapProbeTest.java
git commit -m "feat(agent): heap event probes with stable object identity"
```

- [ ] **Step 6: Add the instrumentation in `LoggingMethodVisitor`**

Array stores arrive with the stack as `..., arrayref, index, value`. The value must be parked in a
temp local so `DUP2` can copy `(arrayref, index)`, then restored. Reuse the existing `TEMP_BASE`
= 500 slot convention already used by the multi-arg call-site path.

Add to `LoggingMethodVisitor.visitInsn`, before the existing `switch`:

```java
            if (isHeapEnabled() && ARRAY_ELEMENT_TYPES.containsKey(opcode)) {
                String elemType = ARRAY_ELEMENT_TYPES.get(opcode);
                boolean isStore = ARRAY_STORE_OPCODES.contains(opcode);
                if (isStore) {
                    Type valueType = Type.getType(ARRAY_VALUE_DESCRIPTORS.get(opcode));
                    mv.visitVarInsn(valueType.getOpcode(Opcodes.ISTORE), TEMP_BASE);
                    mv.visitInsn(Opcodes.DUP2);
                    mv.visitLdcInsn(locationLabel);
                    mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
                    mv.visitLdcInsn(elemType);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logArrayStore",
                            LOG_ARRAY_DESC, false);
                    mv.visitVarInsn(valueType.getOpcode(Opcodes.ILOAD), TEMP_BASE);
                } else {
                    mv.visitInsn(Opcodes.DUP2);
                    mv.visitLdcInsn(locationLabel);
                    mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
                    mv.visitLdcInsn(elemType);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logArrayLoad",
                            LOG_ARRAY_DESC, false);
                }
            }
```

with, in `LoggingMethodVisitor`:

```java
        private static final String LOG_ARRAY_DESC =
                "(Ljava/lang/Object;ILjava/lang/String;ILjava/lang/String;)V";
        private static final String LOG_FIELD_DESC =
                "(Ljava/lang/Object;Ljava/lang/String;ILjava/lang/String;)V";
        private static final int TEMP_BASE = 500;

        private static final Map<Integer, String> ARRAY_ELEMENT_TYPES = Map.ofEntries(
                Map.entry(Opcodes.IALOAD, "int"),    Map.entry(Opcodes.IASTORE, "int"),
                Map.entry(Opcodes.LALOAD, "long"),   Map.entry(Opcodes.LASTORE, "long"),
                Map.entry(Opcodes.FALOAD, "float"),  Map.entry(Opcodes.FASTORE, "float"),
                Map.entry(Opcodes.DALOAD, "double"), Map.entry(Opcodes.DASTORE, "double"),
                Map.entry(Opcodes.AALOAD, "ref"),    Map.entry(Opcodes.AASTORE, "ref"),
                Map.entry(Opcodes.BALOAD, "byte"),   Map.entry(Opcodes.BASTORE, "byte"),
                Map.entry(Opcodes.CALOAD, "char"),   Map.entry(Opcodes.CASTORE, "char"),
                Map.entry(Opcodes.SALOAD, "short"),  Map.entry(Opcodes.SASTORE, "short"));

        private static final Set<Integer> ARRAY_STORE_OPCODES = Set.of(
                Opcodes.IASTORE, Opcodes.LASTORE, Opcodes.FASTORE, Opcodes.DASTORE,
                Opcodes.AASTORE, Opcodes.BASTORE, Opcodes.CASTORE, Opcodes.SASTORE);

        private static final Map<Integer, String> ARRAY_VALUE_DESCRIPTORS = Map.of(
                Opcodes.IASTORE, "I", Opcodes.LASTORE, "J", Opcodes.FASTORE, "F",
                Opcodes.DASTORE, "D", Opcodes.AASTORE, "Ljava/lang/Object;",
                Opcodes.BASTORE, "B", Opcodes.CASTORE, "C", Opcodes.SASTORE, "S");
```

- [ ] **Step 7: Add field instrumentation**

Override `visitFieldInsn` in `LoggingMethodVisitor`:

```java
        @Override
        public void visitFieldInsn(int opcode, String owner, String name, String descriptor) {
            if (isHeapEnabled()) {
                String fieldSig = "<" + owner.replace('/', '.') + ": "
                        + Type.getType(descriptor).getClassName() + " " + name + ">";
                if (opcode == Opcodes.GETFIELD) {
                    mv.visitInsn(Opcodes.DUP);
                    emitFieldProbe("logFieldLoad", fieldSig);
                } else if (opcode == Opcodes.PUTFIELD) {
                    Type valueType = Type.getType(descriptor);
                    mv.visitVarInsn(valueType.getOpcode(Opcodes.ISTORE), TEMP_BASE);
                    mv.visitInsn(Opcodes.DUP);
                    emitFieldProbe("logFieldStore", fieldSig);
                    mv.visitVarInsn(valueType.getOpcode(Opcodes.ILOAD), TEMP_BASE);
                } else {
                    // GETSTATIC / PUTSTATIC: no receiver on the stack, so pass null.
                    mv.visitInsn(Opcodes.ACONST_NULL);
                    emitFieldProbe(opcode == Opcodes.GETSTATIC ? "logFieldLoad" : "logFieldStore",
                            fieldSig);
                }
            }
            super.visitFieldInsn(opcode, owner, name, descriptor);
        }

        private void emitFieldProbe(String method, String fieldSig) {
            mv.visitLdcInsn(locationLabel);
            mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
            mv.visitLdcInsn(fieldSig);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, method, LOG_FIELD_DESC, false);
        }
```

Note the field signature is built to match Jimple's rendering exactly —
`<com.example.A: int count>` — so Task 6 can compare the two verbatim with no normalisation.

- [ ] **Step 8: Update the agent's class-level documentation**

Add a Mode 7 section to the `LoggingAgent` Javadoc block describing
`-Dlogging.agent.heap=true` and the four event shapes, matching the style of Modes 1–6, and add
the corresponding `System.err.println` banner line in `premain` alongside the existing ones.

- [ ] **Step 9: Run the agent suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS — all existing agent tests plus `HeapProbeTest`.

- [ ] **Step 10: Commit**

```bash
git add logging-agent
git commit -m "feat(agent): instrument array and field reads/writes as Mode 7"
```

---

### Task 5: The provenance fixture

**Files:**
- Create: `test-fixtures/src/com/example/app/ProvenanceSubject.java`
- Create: `test-fixtures/tests/com/example/app/ProvenanceSubjectTest.java`

**Interfaces:**
- Produces: `com.example.app.ProvenanceSubject` with `int run(int seed)`. Used by Task 7.

**The fixture must be built to break the matcher.** A small subject class naturally has one array
operation per line with distinct types, so approximate matching would succeed perfectly and prove
nothing — a fixture agrees with whatever shape was written into it. Line 26 below therefore
deliberately contains two same-kind, same-element-type array operations, which the semantic
matcher *cannot* disambiguate. Task 7 asserts the ambiguity detector fires on exactly it.

The negative controls are `DECOY` (stored into `buf[0]`), the local `noise`, and the field
`untouched`. None may appear in the sink's provenance.

- [ ] **Step 1: Write the fixture**

```java
package com.example.app;

/**
 * Subject for dynamic provenance experiments: a source value reaches a sink through arithmetic,
 * an array cell, a field, and a call.
 *
 * <p>Line numbers matter here — the tests assert against them. Keep the layout stable.
 */
public class ProvenanceSubject {

  private static final int DECOY = 999;

  private int stashed;
  private int untouched = 7;

  public int run(int seed) {
    int scaled = seed * 3 + 1;
    int noise = 42;
    int[] buf = new int[4];
    buf[2] = scaled;
    buf[0] = DECOY;
    buf[3] = buf[2] + buf[0];
    this.stashed = buf[2];
    int mixed = helper(this.stashed);
    return mixed + (noise - noise);
  }

  private int helper(int v) {
    return v ^ 7;
  }
}
```

`buf[3] = buf[2] + buf[0];` is the deliberate ambiguity: one line, two `int` array loads, which
the `(line, op kind, element type, store-vs-load)` key cannot tell apart. `noise - noise` keeps
`noise` genuinely dead with respect to the sink's *value* while still being read, so a tracker
that conflates "was read on this line" with "contributed to the sink" fails the negative control.

- [ ] **Step 2: Write the test**

```java
package com.example.app;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class ProvenanceSubjectTest {

  @Test
  void runComputesSinkFromSeedThroughArrayFieldAndCall() {
    // seed=5 -> scaled=16 -> buf[2]=16 -> stashed=16 -> helper(16)=16^7=23 -> 23+0
    assertEquals(23, new ProvenanceSubject().run(5));
  }
}
```

- [ ] **Step 3: Run the test to verify it passes**

Compile and run it the way `test-fixtures/` already builds and runs its tests — read
`test-fixtures/run-e2e.sh` and follow the existing compilation invocation. The fixture must be
compiled with `-g` so local variable names survive into the class file.

Expected: PASS. If it fails, the arithmetic in the comment is the specification — fix the fixture,
not the assertion.

- [ ] **Step 4: Commit**

```bash
git add test-fixtures/src/com/example/app/ProvenanceSubject.java \
        test-fixtures/tests/com/example/app/ProvenanceSubjectTest.java
git commit -m "test(fixtures): provenance subject with negative controls and an ambiguous line"
```

---

### Task 6: `trace-refine` — join the trace to the artifact

**Files:**
- Create: `python/org/mojo/tools/trace_refine_types.py`
- Create: `python/org/mojo/tools/trace_refine.py`
- Test: `python/tests/test_trace_refine.py`
- Modify: `python/pyproject.toml`
- Create: `docs/tools/trace-refine.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: agent NDJSON (Task 4 shapes); `ddg-inter-cfg` artifact JSON with `ARRAY` edges (Task 3).
- Produces: a refined artifact of the *same schema*, so `ddg-slice` and `ddg-format` work
  unchanged, plus `metadata.refinement` carrying `{"mapped": M, "ambiguous": N, "array_edges": A, "heap_edges_pruned": P}`.
- CLI: `trace-refine --artifact <path> --trace <path> [--output <path>]`.

**The two join operations.** Everything else from the spec is deferred.

1. **Fill the array hole.** For each `aget` at `seq s` with key `(arr, idx)`, the joining `aput` is
   the one with the greatest `seq < s` and the same key. Emit an `ARRAY` edge from the store's
   statement to the load's statement. Last-write-wins on an ordered trace is exact, including
   across loop iterations.
2. **Prune HEAP edges.** A static `HEAP` edge survives only if some `(fput, fget)` pair joined that
   same `(write stmt, read stmt)`. Everything else was may-alias noise.

**Statement mapping is approximate and must report its ambiguity.** A candidate DDG node matches
an event when its `method` resolves to the event's `(cls, m)`, its `line` equals the event's `l`,
and its `stmt` text is the right shape (array store, array load, field read of that signature,
field write of that signature). Exactly one candidate maps. Two or more is an **ambiguity**: the
event is *not* mapped and the counter increments. Never pick the first candidate.

Jimple element types normalise to the agent's vocabulary before comparison: `boolean` → `byte`,
and any non-primitive → `ref`.

- [ ] **Step 1: Write the types module**

```python
"""Types for the trace-refine pass: agent heap events and refinement results."""

from enum import Enum
from typing import TypedDict


class OpKind(Enum):
    """Agent heap event kinds. Values are the wire format emitted by LoggingAgent Mode 7."""

    ARRAY_PUT = "aput"
    ARRAY_GET = "aget"
    FIELD_PUT = "fput"
    FIELD_GET = "fget"


PRIMITIVE_ELEMENT_TYPES = frozenset(
    {"int", "long", "float", "double", "byte", "char", "short"}
)


class HeapEvent(TypedDict):
    """One heap read or write observed at runtime."""

    kind: OpKind
    cls: str
    method: str
    line: int
    seq: int
    obj: int
    index: int
    element_type: str
    field: str


class RefinementStats(TypedDict):
    """Population figures reported alongside every refinement. Never a bare count."""

    mapped: int
    ambiguous: int
    events_total: int
    array_edges: int
    heap_edges_pruned: int
    heap_edges_total: int


def normalise_element_type(jimple_type: str) -> str:
    """Map a Jimple array element type onto the agent's opcode-derived vocabulary.

    The agent cannot distinguish String[] from Object[] (both are AASTORE), and uses BASTORE for
    both byte[] and boolean[]. Both sides must therefore agree on the coarser vocabulary.
    """
    if jimple_type == "boolean":
        return "byte"
    if jimple_type in PRIMITIVE_ELEMENT_TYPES:
        return jimple_type
    return "ref"
```

- [ ] **Step 2: Write the failing tests**

```python
"""Tests for the trace-refine pass."""

from org.mojo.tools.trace_refine import (
    join_array_events,
    map_events_to_statements,
    refine,
)
from org.mojo.tools.trace_refine_types import OpKind, normalise_element_type


def _event(kind: OpKind, seq: int, line: int, obj: int = 1, index: int = 0) -> dict:
    return {
        "kind": kind,
        "cls": "com.example.app.ProvenanceSubject",
        "method": "run",
        "line": line,
        "seq": seq,
        "obj": obj,
        "index": index,
        "element_type": "int",
        "field": "",
    }


def test_normalise_element_type_collapses_refs_and_booleans():
    assert normalise_element_type("int") == "int"
    assert normalise_element_type("boolean") == "byte"
    assert normalise_element_type("java.lang.String") == "ref"
    assert normalise_element_type("com.example.app.Widget") == "ref"


def test_join_array_events_takes_the_latest_store_before_the_load():
    events = [
        _event(OpKind.ARRAY_PUT, seq=1, line=21, index=2),
        _event(OpKind.ARRAY_PUT, seq=2, line=22, index=2),
        _event(OpKind.ARRAY_GET, seq=3, line=24, index=2),
    ]

    pairs = join_array_events(events)

    assert len(pairs) == 1
    store, load = pairs[0]
    assert store["seq"] == 2, "the latest store before the load must win"
    assert load["seq"] == 3


def test_join_array_events_ignores_stores_to_other_cells():
    events = [
        _event(OpKind.ARRAY_PUT, seq=1, line=21, index=0),
        _event(OpKind.ARRAY_PUT, seq=2, line=22, index=2),
        _event(OpKind.ARRAY_GET, seq=3, line=24, index=2),
    ]

    pairs = join_array_events(events)

    assert len(pairs) == 1
    assert pairs[0][0]["seq"] == 2, "a store to a different cell must not join"


def test_join_array_events_ignores_stores_to_other_arrays():
    events = [
        _event(OpKind.ARRAY_PUT, seq=1, line=21, obj=9, index=2),
        _event(OpKind.ARRAY_GET, seq=2, line=24, obj=1, index=2),
    ]

    assert join_array_events(events) == []


def test_join_array_events_across_loop_iterations_keeps_only_the_last_write():
    events = [
        _event(OpKind.ARRAY_PUT, seq=1, line=30, index=0),
        _event(OpKind.ARRAY_GET, seq=2, line=31, index=0),
        _event(OpKind.ARRAY_PUT, seq=3, line=30, index=0),
        _event(OpKind.ARRAY_GET, seq=4, line=31, index=0),
    ]

    pairs = join_array_events(events)

    assert [(p[0]["seq"], p[1]["seq"]) for p in pairs] == [(1, 2), (3, 4)]


def test_map_events_reports_ambiguity_instead_of_guessing():
    nodes = [
        {"id": "m#s0", "method": "<com.example.app.ProvenanceSubject: int run(int)>",
         "stmt_id": "s0", "stmt": "$i0 = buf[2]", "line": 26},
        {"id": "m#s1", "method": "<com.example.app.ProvenanceSubject: int run(int)>",
         "stmt_id": "s1", "stmt": "$i1 = buf[0]", "line": 26},
    ]
    events = [_event(OpKind.ARRAY_GET, seq=1, line=26, index=2)]

    mapping, ambiguous = map_events_to_statements(events, nodes)

    assert mapping == {}, "an ambiguous event must not be mapped"
    assert ambiguous == 1, "the ambiguity must be counted, not silently resolved"


def test_map_events_maps_a_unique_candidate():
    nodes = [
        {"id": "m#s0", "method": "<com.example.app.ProvenanceSubject: int run(int)>",
         "stmt_id": "s0", "stmt": "$i0 = buf[2]", "line": 24},
        {"id": "m#s1", "method": "<com.example.app.ProvenanceSubject: int run(int)>",
         "stmt_id": "s1", "stmt": "buf[2] = scaled", "line": 21},
    ]
    events = [_event(OpKind.ARRAY_GET, seq=1, line=24, index=2)]

    mapping, ambiguous = map_events_to_statements(events, nodes)

    assert ambiguous == 0
    assert mapping[1] == "m#s0"


def test_refine_reports_populations_not_bare_counts():
    artifact = {
        "metadata": {"root": "<com.example.app.ProvenanceSubject: int run(int)>"},
        "calltree": {"nodes": [], "edges": []},
        "ddg": {"nodes": [], "edges": []},
        "field_types": {},
    }

    refined = refine(artifact, [])

    stats = refined["metadata"]["refinement"]
    assert stats["events_total"] == 0
    assert stats["mapped"] == 0
    assert stats["ambiguous"] == 0
    assert stats["heap_edges_total"] == 0
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_trace_refine.py -v`
Expected: FAIL — `ModuleNotFoundError: org.mojo.tools.trace_refine`.

- [ ] **Step 4: Implement `trace_refine.py`**

Implement, in functional style, with no `None` returns and no `Optional` annotations:

- `parse_trace(lines: list[str]) -> list[HeapEvent]` — parse NDJSON, keeping only the four heap
  event types, mapping `t` onto `OpKind`, `arr`/`obj` onto `obj`, `idx` onto `index`, `et` onto
  `element_type`, `f` onto `field`, and defaulting every absent key to `""`/`0`.
- `join_array_events(events) -> list[tuple[HeapEvent, HeapEvent]]` — sort by `seq`, sweep forward
  holding `latest: dict[tuple[int, int], HeapEvent]` keyed on `(obj, index)`; each `ARRAY_GET`
  emits a pair with the current entry for its key, or nothing when the key is absent.
- `join_field_events(events) -> list[tuple[HeapEvent, HeapEvent]]` — identical, keyed on
  `(obj, field)`.
- `map_events_to_statements(events, nodes) -> tuple[dict[int, str], int]` — returns `seq -> node id`
  and the ambiguity count. Candidates match on method class/name, line, and statement shape.
  Zero candidates: skipped, not counted as ambiguous. One: mapped. Two or more: ambiguity.
- `refine(artifact: dict, events: list[HeapEvent]) -> dict` — applies both joins, adds `ARRAY`
  edges (deduplicated on `(from, to)`), removes `HEAP` edges with no joined pair, and writes
  `metadata.refinement`. Returns a new dict; the input is never mutated.
- `main()` — argparse over `--artifact`, `--trace`, `--output`, reading stdin when `--artifact` is
  absent and writing stdout when `--output` is absent, matching `ddg_format.py`'s conventions.
  Statistics go to `logging`, not `print`, except in `main` itself.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_trace_refine.py -v`
Expected: PASS, 8 tests.

- [ ] **Step 6: Add an immutability test and re-run**

```python
def test_refine_does_not_mutate_input():
    artifact = {
        "metadata": {"root": "r"},
        "calltree": {"nodes": [], "edges": []},
        "ddg": {"nodes": [], "edges": [
            {"from": "a#s0", "to": "b#s1", "edge_info": {"kind": "HEAP", "field": "<A: int f>"}}
        ]},
        "field_types": {},
    }
    original = copy.deepcopy(artifact)

    refine(artifact, [])

    assert artifact == original, "refine must not mutate its input artifact"
```

Run: `cd python && uv run pytest tests/test_trace_refine.py -v`
Expected: PASS, 9 tests.

- [ ] **Step 7: Register the entry point and write the docs**

Add to `python/pyproject.toml` under `[project.scripts]`:

```toml
trace-refine = "org.mojo.tools.trace_refine:main"
```

Write `docs/tools/trace-refine.md` following the structure of `docs/tools/ddg-slice.md`:
invocation, options table, input, output schema, examples, notes. State plainly that the
statement mapping is approximate, that ambiguous events are dropped rather than guessed, and that
`metadata.refinement` reports the populations.

Add a row to the tool table in `README.md` alongside the other Python tools.

- [ ] **Step 8: Run the full Python suite and commit**

Run: `cd python && uv run pytest && uv run pyright`
Expected: PASS, clean.

```bash
git add python docs/tools/trace-refine.md README.md
git commit -m "feat(trace-refine): join heap trace to DDG by last-write-wins"
```

---

### Task 7: End-to-end provenance test

**Files:**
- Create: `test-fixtures/run-provenance-e2e.sh`
- Modify: `test-fixtures/run-e2e.sh` — invoke the new script

**Interfaces:**
- Consumes: everything above.

**This is the task that validates the gates.** Per the repo's verification rules a gate never
observed failing is an unvalidated gate, so this test asserts three things that would each be
trivially satisfiable by a broken implementation, and one that would not.

- [ ] **Step 1: Write the end-to-end script**

The script must, using the existing `scripts/bytecode.sh` and `run-e2e.sh` conventions:

1. Compile `test-fixtures/src` with `-g`.
2. Run `ProvenanceSubjectTest` under
   `-javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=<patterns.json>`
   with `-Dlogging.agent.heap=true -Dlogging.agent.json=true -Dlogging.agent.output=$OUT/trace.ndjson`,
   where the patterns file scopes instrumentation to `com.example.app`.
3. Build the artifact:
   `calltree ... | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --unbounded > $OUT/ddg-artifact.json`
   rooted at `<com.example.app.ProvenanceSubject: int run(int)>`.
4. `uv run --project python trace-refine --artifact $OUT/ddg-artifact.json --trace $OUT/trace.ndjson --output $OUT/refined.json`
5. `scripts/bytecode.sh ... ddg-slice --input $OUT/refined.json --method '<com.example.app.ProvenanceSubject: int run(int)>' --local-var mixed --output $OUT/slice.json`

- [ ] **Step 2: Assert the positive result**

```bash
jq -e '[.nodes[].stmt] | any(test("seed"))' "$OUT/slice.json" > /dev/null \
  || { echo "FAIL: sink provenance does not reach the source variable 'seed'"; exit 1; }
```

- [ ] **Step 3: Assert the negative controls, with populations**

```bash
TOTAL=$(jq '.nodes | length' "$OUT/slice.json")
DECOYS=$(jq '[.nodes[].stmt | select(test("999|DECOY|noise|untouched"))] | length' "$OUT/slice.json")
echo "negative controls: $DECOYS decoy / $TOTAL nodes walked"
[ "$TOTAL" -gt 0 ] || { echo "FAIL: empty slice — a zero count here is not a pass"; exit 1; }
[ "$DECOYS" -eq 0 ] || { echo "FAIL: $DECOYS decoy node(s) reached the sink"; exit 1; }
```

The `$TOTAL -gt 0` guard is the point: without it, an empty slice would satisfy the decoy
assertion perfectly. A count of zero is a claim and must be earned.

- [ ] **Step 4: Assert the ambiguity detector actually fires**

```bash
AMBIG=$(jq '.metadata.refinement.ambiguous' "$OUT/refined.json")
[ "$AMBIG" -ge 1 ] || {
  echo "FAIL: the ambiguity detector never fired, but ProvenanceSubject.java line 26"
  echo "      ('buf[3] = buf[2] + buf[0]') is deliberately unmappable. Either the detector"
  echo "      is broken or the fixture no longer contains the ambiguous line."
  exit 1
}
```

This is the gate on the gate. Approximate mapping is now the permanent design, so a silently
non-functioning ambiguity detector would be the single most dangerous failure in the system.

- [ ] **Step 5: Prove the negative controls can fail**

Run the suite once with the fixture temporarily altered so the source flows into the decoy cell —
change `buf[0] = DECOY;` to `buf[0] = scaled;` and `int mixed = helper(this.stashed);` to read
`buf[0]` instead. Confirm the Step 3 assertion **fails**. Then revert.

Record the observed failure output in the commit message. A negative control never seen failing
proves nothing.

- [ ] **Step 6: Wire into the E2E suite and run everything**

Run: `test-fixtures/run-e2e.sh`
Expected: PASS, including the new provenance case, with the counts printed.

- [ ] **Step 7: Commit**

```bash
git add test-fixtures/run-provenance-e2e.sh test-fixtures/run-e2e.sh
git commit -m "test(e2e): end-to-end sink-to-source provenance over the real agent"
```

---

## Deferred

Recorded so they are not silently lost:

- **Join operation 3** — prune DDG nodes never executed, using the agent's existing line-trace events.
- **Join operation 4** — resolve virtual dispatch from `enter` events.
- **Level 2 local probes** — `(frameId, slot, seq)` for execution-granular local def-use.
- **Option A mapping** — reflecting `AsmMethodSource.insnToStmt` for an exact statement mapping,
  contingent on it surviving SootUp's body interceptors.
- **The shadow-stack oracle** — [2026-08-04-dynamic-provenance-shadow-stack-design.md](../specs/2026-08-04-dynamic-provenance-shadow-stack-design.md).
- **JDK call summaries** — heap writes inside uninstrumented callees are invisible; reads of such
  cells should emit an explicit `unknown` marker rather than being silently dropped.
