# DDG Slice: AST-Derived Facts, Terminal Constants, and Value-Flow Slicing

Supersedes the "Proposed fix" section of `docs/ddg-slice-receiver-conflation-bug.md`, whose
diagnosis this design contradicts on evidence.

## Problem

A backward slice of one argument returns string constants belonging to an unrelated receiver's
construction chain. A consumer extracting string constants from the slice gets the right answer and
a wrong one, with nothing to tell them apart.

Diagnosing it surfaced a second, independent defect: the argument extraction that builds
CONST_PARAM edges splits Jimple statement text on `,`, so a comma inside a string literal corrupts
one constant and drops the rest.

## Reproduction

| fixture | slice | result |
|---|---|---|
| `ReceiverConflationFixture` | `Remote.dao(pgm)` | `"PGM001"` **and** `"ejb/example/service/RemoteHome"`; 5 of 26 nodes unrelated |
| `HeapReceiverFixture` | `sink(pgm)` | `"jndi/unrelated/HolderHome"`; 3 of 15 nodes unrelated |
| `ConstArgFixture` (existing) | `sink(name)` | `"PGM0001"` **and** `1300` |
| `CommaArgFixture` | `middle("PGM,001", 1300)` | **1** CONST_PARAM edge, value `"PGM` — `1300` lost entirely |

"Unrelated" counts nodes belonging to a class the traced value never flows through, the same
rule the Effect table uses.

The comma case against its control, the same shape without a comma: 1 edge with a truncated value
versus 2 edges with both literals intact.

## Diagnosis: three independent causes

The bug report attributes everything to `LocalEdge`/`ParamEdge`/`ReturnEdge` not recording which
local they are a reaching-definition for. That is the cause of none of the three.

### Cause 1 — rendered text treated as a data format (actively wrong, silently lossy)

`InterProcEdgeBuilder.extractArgLocal` finds the argument list with `lastIndexOf('(')` and
`split(",")`. Jimple statement text is a rendering for humans, not a grammar: a string literal
containing `,` or `(` breaks it. Measured above — one constant truncated, the next silently absent.

Not confined to one method. Across `DdgSliceBuilder`, `InterProcEdgeBuilder` and `FieldDepEnricher`
there are 35 sites parsing statement text with `indexOf`, `substring`, `startsWith`, `split` and
four regexes (17 in `DdgSliceBuilder`, 14 in `InterProcEdgeBuilder`, 4 in
`FieldDepEnricher`).

### Cause 2 — a literal stored where a local name belongs (a genuine defect)

`DdgSliceBuilder:81-84`:

```java
} else if (edge.edgeInfo() instanceof ConstParamEdge cpe) {
  // The flow stops here: the value is the literal at the call site, not a local.
  fromLocal = cpe.value();
}
```

The comment says the flow stops. The code enqueues the call-site node anyway, with a quoted literal
in the field every other branch fills with a local name. That node is then expanded like any other,
and its RETURN edge descends back into the callee body, sweeping up every sibling argument and every
receiver chain below. In `ReceiverConflationFixture` this one step accounts for 22 of 26 reached
nodes.

### Cause 3 — the traversal is right and the question is wrong (not a defect)

On `$stack2 = $stack1.<Holder: pgm>`, following `$stack1` is correct backward dataflow: the value
read depends on which object it was read from. Likewise `$s = virtualinvoke remote.fetch(p)`
genuinely depends on `remote`. No edge-model change fixes this, because the edges are correct.

Two different questions are answered by one traversal:

- *what influences this value* — includes the receiver; correct as-is
- *what value reached this argument* — must not follow the receiver

The reported false positives are Cause 3, reached via Cause 2.

## Rejected: tagging edges with `targetLocal`

The bug report filters incoming edges to those whose `targetLocal` equals the tracked local. At a
visited node the tracked local is the one that node **defines**; incoming edges are
reaching-definitions of locals it **uses**. Those never coincide at an assignment, so the filter
prunes nearly everything:

| slice | current | with `targetLocal` filter |
|---|---|---|
| `Remote.dao(pgm)` — the bug | 26 nodes | 4 nodes |
| `Delegate.getData($stack4)` — control | 26 nodes | **2 nodes** |
| `Delegate.getData(remote)` — control | 10 nodes | **2 nodes** |

Both controls collapse: the legitimate slice of an assign-invoke's own LHS, and of the receiver
itself, are destroyed. It appears to fix the bug case only because the literal `"PGM001"` matches no
local — the same accident as Cause 2. On `HeapReceiverFixture` it trimmed 15 nodes to 13 and the
leak survived. Rejected as incorrect and insufficient.

## Where facts may be derived

`DdgSliceCommand` builds no tracer: it deserializes an `Artifact` from stdin or `--input` and
nothing else. The slicer therefore has **no access to the Jimple AST** — method bodies are not in
the artifact, and requiring them would break the file-and-stdin pipeline the E2E tests rely on.

This fixes the architecture of the fix:

> Every fact is derived **once, from the SootUp AST, in the producer that holds it**, and travels to
> the slicer as typed data. The slicer derives nothing and parses nothing.

which is this repo's rule about passing decisions through data rather than re-deriving them
downstream, applied literally.

## Design

Three changes, in dependency order. None introduces text parsing; Change S removes what exists.

### Change S — AST-derived typed facts replace text parsing and bare maps

**S(a) — extract on the AST.** The producers already hold `Stmt` objects and already pattern-match
them (`DdgInterCfgMethodGraphBuilder`, `StmtAnalyzer`, `CallSiteIndex`, `ValueToMap`). All
extraction moves onto that AST:

| fact | AST source |
|---|---|
| defined local | `JAssignStmt.getLeftOp()` / `JIdentityStmt.getLeftOp()` `instanceof Local` |
| argument *i* | `AbstractInvokeExpr.getArg(i)` |
| is argument constant | `Constant` subtype — `StringConstant`, `IntConstant`, `NullConstant`, … |
| parameter index | `JIdentityStmt` with `JParameterRef.getIndex()` |
| field read / write + base | `JInstanceFieldRef.getFieldSignature()` / `.getBase()`; `JStaticFieldRef` |
| returned local | `JReturnStmt.getOp() instanceof Local` |
| invoke receiver | `AbstractInstanceInvokeExpr.getBase()` |

`FieldDepEnricher` already receives `tracer::resolveMethod`, so it can reach bodies; its two
regexes retire in favour of `JInstanceFieldRef`, which also picks up the static-field and array-ref
cases the regexes silently missed.

**S(b) — carry the facts as typed records.** `DdgNode` currently exposes `Map<String, Object>`
for `leftOp`, `rightOp`, `invokeExpr`, `returnOp`. Those are bare dicts at a public interface, and
consuming them means string-keyed `get("kind")` sniffing and `(String)` casts — a projection of the
AST, not the AST. They are replaced by sealed-interface records in `bytecode-model`, mirroring the
`EdgeInfo` pattern already in use:

```java
public sealed interface Operand permits LocalRef, ConstantRef, ParameterRef,
                                        InstanceFieldRef, StaticFieldRef, ArrayRef,
                                        NewRef, InvokeRef, OtherRef { ... }
```

with `kind` becoming the record type rather than a string, and `Jackson` `@JsonSubTypes` handling
serialisation exactly as it does for `EdgeInfo`.

**S(c) — precompute the value/base split.** `baseOnly` (Change R's input) is computed on the AST at
build time and carried on `DdgNode`:

```
baseOnlyLocals(stmt) =        # computed from the AST, once, in the producer
    { instance invoke base }
  ∪ { instance field ref base, either side }
  ∪ { array ref base }
  minus
    { every invoke argument that is a Local }
  ∪ { the RHS when it is a bare Local }
```

The subtraction is load-bearing: in `$x = virtualinvoke $a.foo($a)` the local `$a` is both receiver
and argument, so it carries value and must not be excluded.

**Constant rendering.** `ConstParamEdge.value`'s contract is "the constant exactly as it appears in
the Jimple call site — `"PGM0001"` with its quotes, `1300`, `null`, `true`". Rendered from a
`Constant` AST node, that becomes an explicit `renderConstant(Constant)` keyed on subtype, not
string passthrough. A string literal containing a comma must round-trip intact; that is the
comma regression test.

**SSA-suffixed names.** `isDefinitionOf` currently also matches `name#N` against `name`. That rule
survives as a comparison on the typed local's name, stated once in one helper rather than
re-derived per call site.

Method *signatures* are a real grammar, unlike rendered statements; `SootSignatureParser` (existing,
in `bytecode-model`) replaces the ad-hoc `indexOf(':')` in `declaringClassOf` and
`extractSubSignature`. `extractLocalId`'s split on `#` is replaced by `DdgNode.stmtId()`, which
already holds the value being recovered.

### Change A — CONST_PARAM is terminal (unconditional bug fix)

When an incoming edge is a `ConstParamEdge`, record the call-site node for provenance and **do not
expand its incoming edges**. Once the traced value is a literal, nothing upstream can influence it.

`SliceNode.localVar` keeps carrying the literal for that one node: `test_const_param_slice.sh:50`
asserts the constant is reported against the call site that wrote it, and that provenance is worth
keeping.

Implementation constraint: mark *this edge* as not worth expanding, not *this node* as finished. A
node reachable by another route must still expand when reached that way — add it to the result set
without enqueuing it, and keep the `visited` guard on worklist admission rather than result
emission.

### Change R — value-flow slicing excludes base-only locals

At each visited node, skip incoming `LOCAL` edges whose source defines a local in that node's
precomputed `baseOnlyLocals`. The slicer performs a set membership test and nothing else.

Only `LOCAL` edges are filtered. `HEAP`, `PARAM`, `CONST_PARAM` and `RETURN` are untouched — a
`HEAP` edge is the write that produced the value, which is what a value-flow slice wants.

There is **no flag**. Receiver chains are never included.

The one feature that structurally depends on tracing a receiver,
`--resolve-receiver-types`, is unaffected: it seeds its own walk on the receiver local, which makes
the receiver the tracked value rather than a base, so R never skips it. Measured — the allocation
site is still reached, from a tighter slice (10 nodes to 6).

Every slice assertion in the suite that can discriminate survives: `test_field_provenance` keeps
both its HEAP and LOCAL edges (9 nodes to 6), all three content assertions in
`test_const_param_slice` hold, `test_var_reassign_slice` is unchanged at 4 nodes, and the
`BwTwoSites` non-emptiness check at `test_ddg_slice.sh:100` keeps 6 edges. No Python consumer reads
slice internals.

A toggle was specced and then removed: nothing needed it. If a case for receiver chains appears, it
gets the flag then, with that case as evidence — the same standard applied to rejecting the
`targetLocal` proposal above. Restoring the old behaviour is a one-line change, skipping the
set-membership test.

## Effect

Unrelated-method nodes reaching a slice of the traced argument:

| shape | current | A only | R only | A + R |
|---|---|---|---|---|
| receiver | 5 | 0 | 0 | 0 |
| heap field-write | 3 | 3 | 0 | 0 |

A alone does not fix the heap shape; R alone fixes both but leaves Cause 2's defect in place. Both
are wanted: A because storing a literal in a local-name field is wrong irrespective of the leak, R
because it is what answers the consumer's question.

## Blast radius

The `DdgNode` operand schema is **Java-only**, verified: the DDG artifact is written through
`BaseCommand`'s `SNAKE_CASE` mapper, while the Python readers of `leftOp`/`rightOp`/`invokeExpr`
(`prolog_extract.py`, `reaching_conditions.py`) consume the IR sidecar, whose records carry
`@JsonNaming(LowerCamelCaseStrategy)`. Nothing in Python reads the DDG node operands. The schema
change therefore does **not** have to land as a single cross-language commit.

`ddg_format.py` and the other DDG consumers read nodes and edges but not operand internals; the E2E
suite is the gate on that claim, and each unit below must keep it green on its own.

## Independently committable units

1. **S1** — `Operand` sealed records in `bytecode-model`, `ValueToMap` emitting them, serialisation
   round-trip tests. No behaviour change.
2. **S2** — `InterProcEdgeBuilder` argument/parameter extraction on the AST, plus
   `renderConstant`. **Fixes the comma defect.** Ships with `CommaArgFixture`.
3. **S3** — `DdgSliceBuilder` reads typed operands; `SootSignatureParser` and `stmtId()` replace the
   signature and id parsing.
4. **S4** — `FieldDepEnricher` matches `JInstanceFieldRef` on the AST; both regexes retire; static
   fields and array refs gain coverage.
5. **S5** — `baseOnlyLocals` computed on the AST and carried on `DdgNode`.
6. **A** — CONST_PARAM terminal.
7. **R** — base-only exclusion in the slicer's LOCAL-edge walk.

S1–S5 are behaviour-preserving except where the text parsing was wrong; each needs a test that
fails before it and passes after. S2 is the one with a user-visible bug fix.

## Testing

**Fixtures**, all synthetic, in `test-fixtures/src/com/example/app/`: `ReceiverConflationFixture`
(written), `HeapReceiverFixture` and `CommaArgFixture` (to add). The heap fixture's slice needs
`ddg-inter-cfg --unbounded`, since `HEAP` edges are opt-in behind that flag.

**Unit tests**, written first:

- `renderConstant` round-trips a string containing `,`, `(`, `)` and an embedded quote
- a two-constant call site whose first literal contains a comma yields two edges at the right indices
- `Operand` records round-trip through Jackson for every subtype
- a CONST_PARAM edge contributes its call-site node and nothing upstream of it
- a call-site node reachable by a second, non-CONST_PARAM route still expands
- a local used only as an invoke receiver is not followed
- a local used only as a field-read base is not followed
- a local that is both receiver and argument **is** followed
- `baseOnlyLocals` is empty for a node with no invoke and no field ref
- a static-field read/write pair produces a HEAP edge (S4's new coverage)

**E2E**, one case per fixture, asserting the constant set by **equality, not containment** — the
current containment assertions are what let this bug pass. Every assertion must be shown to fail
against pre-change behaviour before being trusted, and must print its population:
`1 constant / 26 nodes checked`, never a bare `0`.

**A pre-existing vacuous gate, found while checking this change.** `test_ddg_slice.sh:20,24` and
`test_inter_proc_slice.sh:38,43` assert only `.nodes | type == "array"` for the
`OrderService.processOrder` / `i0` seed, and replaying that walk returns **0 nodes**. An empty slice
satisfies those assertions, while `test_ddg_slice.sh:72,76` asserts the *nonexistent*-local case
yields `length == 0` — so the positive and negative cases are currently indistinguishable. Those
assertions are evidence for nothing, in either direction, and cannot be used to judge this change.
Independent of this work; worth its own fix, which is to find a seed in that method that actually
has a reaching definition and assert a specific node set.

**Inverted test.** `test_const_param_slice.sh:41-44` currently documents the conflation as intended
over-approximation. That comment asserts the bug and must be replaced, not edited around.

## Out of scope

- **`python/org/mojo/tools/jimple_parse.py`.** `parse_invoke_expr(stmt: str)` parses Jimple
  statement text in Python with a regex and balanced-bracket scanning — the same anti-pattern, in
  the prolog/`ast-emit` pipeline rather than the DDG one, reading the IR sidecar. Fixing it means
  emitting the sidecar's invoke operands as typed data too. Recorded here as a known instance;
  it needs its own design.
- **Sibling-argument constants in statement text.** A call-site statement names every argument, so a
  consumer scraping node `stmt` will always see sibling constants. No traversal change prevents it;
  the per-parameter answer is the `CONST_PARAM` edge value, matched by argument index. A consumer
  contract to document, not a slicer defect.
- **Tagging edges with the local they carry.** Rejected above. If a case survives A and R that
  genuinely needs per-local edge identity, it gets its own design with that case as evidence.
- **Path sensitivity.** Unchanged; slices remain may-analyses.
- **Retiring `stmt` from the artifact.** It stays: it is the human-readable rendering every slice
  consumer displays. The rule is that nothing *parses* it.
