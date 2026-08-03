# Trace-Refined DDG — Static Skeleton, Dynamic Refinement

**Date:** 2026-08-04
**Status:** Design, awaiting approval
**Classification:** Heavy (spans agent, Java analysis, Python query)
**Supersedes as primary approach:** [2026-08-04-dynamic-provenance-shadow-stack-design.md](2026-08-04-dynamic-provenance-shadow-stack-design.md)

## Goal

Given a sink variable, produce its provenance chain back to the source variable through
arbitrary transformations — arithmetic, array cells, fields, and method calls.

The static DDG supplies the skeleton; a runtime trace refines it. Neither alone suffices: the
static side cannot model the heap precisely, and the runtime side cannot see which reads
produced the value a write stored.

## Relationship to the shadow-stack design

The shadow-stack spec remains valid and is retained deliberately, but its role changes. It
becomes the **oracle**, not the product.

The reason is stated in that spec's own terms: a mirror of the operand stack must stay in
lockstep with the real machine, and every fragility follows from that invariant — exception
handler resync, javac's duplicated `finally` blocks, baton leaks when a throw occurs between
the invoke probe and callee entry, and completeness across the opcode set. Each failure produces
plausible provenance rather than a crash.

This design maintains **no parallel state**. Joins are last-write-wins over an ordered event
log. A missing event degrades that one join locally; it cannot corrupt the graph globally. That
is the difference between failing loudly and locally, and failing quietly and globally.

The shadow stack's value here is that it reconstructs nothing — labels are carried, not inferred
— so it has no statement-to-event mapping problem at all. That makes it the independent oracle
this design's join requires, and satisfies the repo rule that a gate must not share the code's
assumptions.

## What the static side already provides

`ddg-inter-cfg` builds an interprocedural DDG over SootUp/Jimple; `ddg-slice` performs the
backward slice. Because Jimple is 3-address form, the operand stack is already eliminated —
there is no stack simulation to write. LOCAL edges come from SootUp's `ReachingDefs`; PARAM and
RETURN edges cross call boundaries.

Three gaps remain, and they are exactly what the trace fills.

### Gap 1 — arrays are not modelled at all

`DdgInterCfgMethodGraphBuilder:114` derives LOCAL edges from `ReachingDefs`, which is
reaching-definitions over Jimple **locals**. An array store `arr[i] = x` defines no local, so it
generates no definition. A later `y = arr[i]` uses the local `arr`, so the resulting edge points
back to the array *allocation*, not to `x`. `EdgeInfo` has LOCAL, HEAP, PARAM, RETURN — there is
no ARRAY kind.

### Gap 2 — field edges are conservative may-alias

`FieldDepEnricher` pairs every write of field `F` with every read of `F` (gated by an injectable
`AliasCheck`), producing HEAP edges under `--unbounded`. Sound, imprecise by construction.

### Gap 3 — it is static

Untaken branches appear in the slice, all loop iterations conflate into one node per statement,
and virtual dispatch is over-approximated by the call graph.

## Architecture

### The four join operations

1. **Fill the array hole.** Trace `(arrayId, index)` store→load pairs become new `ARRAY` edges.
   Exact — no may-alias, because at runtime there is one concrete array with one identity.
2. **Prune HEAP edges.** A static write→read pair survives only if the trace observed both on the
   same `objectId`. Removes may-alias false positives.
3. **Prune unexecuted statements.** Line and branch events say what actually ran; DDG nodes never
   executed are dropped. The largest noise reduction of the four.
4. **Resolve dispatch.** `enter` events give the actual callee, collapsing call-graph
   over-approximation.

`ddg-slice` then runs unchanged over the refined graph, and `ddg-format` renders it.

### Last-write-wins is exact, including across loop iterations

Trace events are ordered. A read at time `t` joins to the *latest* write to that key before `t`.
On a concrete trace this is not an approximation — it is the definition of what happened.

This matters for a case that would otherwise be lost:

```java
int x = 0;
for (int i = 0; i < n; i++) { x = arr[i]; }   // overwritten, not accumulated
sink = x;                                      // truly depends only on arr[n-1]
```

A purely static slice reports `arr[0..n-1]`, because one DDG node covers all `n` executions.
Ordered last-write-wins reports `arr[n-1]` alone.

Note this is a **precision** gain, not a soundness one. Backward slicing is a transitive closure,
so even the conflated static slice reaches the true source — a loop's self-edge terminates on the
visited set and the initial definition is still in the result. What conflation costs is the
inclusion of values that were overwritten and never reached the sink.

### The precision dial

Precision is a dial set by which probes are enabled, not a fixed property of the design.

- **Level 0 — no trace.** The plain static slice. The tool degrades to today's behaviour.
- **Level 1 — heap probes.** `xASTORE`/`xALOAD` emitting `(arrayId, index)`, `PUT*`/`GET*`
  emitting `(objectId, fieldSig)`, plus the line/branch/enter events the agent already emits.
  Yields **statement granularity**, with exact heap edges.
- **Level 2 — local probes.** Local stores and loads emitting `(frameId, slot, seq)`. Yields
  **execution granularity**: last-write-wins resolves which execution of a definition reaches
  which execution of a use.

Level 2 needs no shadow stack, because it never needs to know an instruction's *inputs* at
runtime — Jimple supplies each statement's inputs statically. The trace supplies only the dynamic
binding. `frameId` is minted by the existing method-entry probe.

Start at Level 1. Move to Level 2 only if the fixture demonstrates the need.

## The statement-to-event mapping

Trace events are bytecode-level; DDG nodes are Jimple `stmt_id`s. This is the weak seam, and the
failure mode is silent: an ARRAY edge attached to the wrong statement yields provenance that is
plausible and wrong.

### Findings (SootUp 2.0.0, verified against the jars)

- `sootup.core.model.Position` exposes only `getFirstLine`, `getLastLine`, `getFirstCol`,
  `getLastCol`. There is **no bytecode offset** on `StmtPositionInfo`. For bytecode-derived
  bodies the position is line-granular.
- `sootup.java.bytecode.frontend.conversion.AsmMethodSource` holds
  `private Map<AbstractInsnNode, Stmt> insnToStmt` and a package-private
  `<A extends Stmt> A getStmt(AbstractInsnNode)`. **The exact mapping exists; it is not public
  API.**

### Options, in preference order

**Option A — reflect `insnToStmt`.** Obtain the `BodySource` from the `SootMethod`, cast to
`AsmMethodSource`, reflectively read `insnToStmt`, and convert `AbstractInsnNode` keys to
ordinals via the `InsnList`. Exact if it works.

Two risks, both of which must be settled by experiment before this option is chosen:

- SootUp applies body interceptors (copy propagation, dead-assignment elimination, aggregation,
  local splitting) *after* conversion. These rewrite the Jimple, so `insnToStmt` may reference
  statements absent from the final `Body`. The presence of a `replacedStmt` field suggests this
  is a real effect, not a hypothetical one.
- Reflection into a private field of a third-party internal class is version-fragile. Acceptable
  for a build-time tool provided the field's existence is asserted at startup and fails loudly.

**Option B — deterministic semantic matching.** Match on `(line, op kind, element type,
store-vs-load)`, plus for fields the field signature, which appears verbatim on both sides.
Collisions become rare and, crucially, **detectable**: two candidate statements matching is a
reported ambiguity, not a silent guess. Ambiguity counts are reported with population, never
suppressed.

**Option C — LLM disambiguation of the residual.** For cases Option B reports as ambiguous, an
LLM correlates the trace event against the candidate Jimple statements at that line. This runs at
build time and emits an inspectable artifact that is frozen and reviewed — never a runtime
component, and never the primary join. It resolves leftovers; it does not create the mapping.

### Instruction ordinal convention

If Option A is used, both sides must count instructions identically. ASM's `InsnList` contains
`LabelNode`, `LineNumberNode` and `FrameNode` alongside real instructions, and the agent reads
with `ClassReader.SKIP_FRAMES` while SootUp may not. **Both sides therefore count only nodes with
a real opcode (`getOpcode() >= 0`)**, which is stable regardless of reader flags. Getting this
wrong shifts every index and is exactly the kind of error that produces a fully-populated,
entirely wrong graph.

## Verification

The repo rule that applies hardest here: *a gate must not share the code's assumption.* A gate
keyed on line numbers, checking a join keyed on line numbers, confirms anything.

- **The oracle is the shadow-stack tracer**, which carries labels rather than reconstructing them
  and therefore has no mapping assumption to share. Run both on the fixture; its chain is ground
  truth for whether the bridged join is correct.
- **Negative controls.** The fixture carries a decoy array cell, an unrelated local, and an
  untouched field. These must be absent from the sink's provenance. Validated by moving the source
  into the decoy cell and confirming the assertions then fire.
- **Populations, not counts.** Every reported figure carries its denominator: `0 ambiguous / N
  events mapped`, `0 decoys / M nodes walked`.
- **Real bytecode end-to-end.** The test runs the real agent over real compiled classes, not
  hand-written event fixtures. A fixture agrees with whatever shape was written into it.
- **Level 1 vs Level 2 must disagree where expected.** The overwritten-scalar case above must
  produce a strictly smaller slice at Level 2. If enabling Level 2 changes nothing, the local
  probes are not being joined.

## Units of work

Independently committable, in order, each with tests written first. Note that units 1 and 2 are
useful with no trace at all.

1. **`ARRAY` edge kind in `ddg-inter-cfg`.** New `EdgeInfo` subtype and an `ArrayDepEnricher`
   mirroring `FieldDepEnricher`. Fills Gap 1 statically and conservatively. Because it is an
   additive post-pass over the built `DdgGraph`, there is no kill semantics to get wrong — array
   stores need gen-without-kill, which `ReachingDefs` cannot express.
2. **Mapping spike.** Determine experimentally whether Option A survives body interceptors. This
   gates the design of everything downstream and must happen before unit 4.
3. **Heap probes in the agent (Level 1).** `xASTORE`/`xALOAD`, `PUT*`/`GET*`, emitting object
   identity, index, instruction ordinal, and sequence number. Object ids from an identity table,
   not `identityHashCode`.
4. **The refinement pass.** Consumes the trace and a `ddg-inter-cfg` artifact; applies the four
   join operations; emits a refined artifact of the same schema so `ddg-slice` and `ddg-format`
   work unchanged.
5. **Fixture and end-to-end test.** Subject class with negative controls, run through the real
   agent, sliced, asserted.
6. **Level 2 local probes.** `(frameId, slot, seq)` and execution-granular last-write-wins.
   Only if unit 5 shows it is needed.

## Non-goals

- JDK internals. Calls into `java.util`/`String` are not instrumented; heap writes inside them are
  invisible. A read of such a cell must emit an explicit `unknown` marker and never be silently
  dropped. Extending to JDK summaries is a separate spec.
- `invokedynamic` and lambdas in phase 1.
- Production use. This is an analysis tool; overhead at Level 1 is roughly 1.5–3×.
