# Dynamic Provenance via Shadow Operand Stack — Design

**Date:** 2026-08-04
**Status:** Design, awaiting approval
**Classification:** Heavy (new subsystem, multiple units)

## Goal

Given a sink variable in a running Java program, produce the exact provenance chain back to
the source variable that ultimately determined it — through arbitrary intervening
transformations: arithmetic, array cells, fields, and method calls.

The mechanism is a JVM agent that maintains a **shadow operand stack** alongside the real one,
propagating provenance labels through every executed instruction. The result is a provenance
DAG built in flight; answering the provenance question is backward reachability over that DAG.

## Why not static analysis

The repo already has a static answer: `ddg-inter-cfg` builds an interprocedural DDG over
SootUp/Jimple and `ddg-slice` performs a backward slice from a seed variable. It is not
sufficient here, for three reasons.

1. **Arrays are not modelled.** `DdgInterCfgMethodGraphBuilder` builds LOCAL edges from
   SootUp's `ReachingDefs`, which is reaching-definitions over Jimple *locals*. An array store
   `arr[i] = x` defines no local, so it generates no definition. A later `y = arr[i]` uses the
   local `arr`, so the resulting edge points back to the array *allocation*, not to `x`. No
   `ARRAY` edge kind exists — `EdgeInfo` has LOCAL, HEAP, PARAM, RETURN only.
2. **Field edges are conservative may-alias.** With `--unbounded`, `FieldDepEnricher` pairs
   every write of field `F` with every read of `F`, gated by an injectable `AliasCheck`. Sound,
   but imprecise by construction.
3. **It is static.** Untaken branches appear in the slice, all loop iterations are conflated
   into one node, and virtual dispatch is over-approximated by the call graph.

The deeper point: **no static analysis models the heap precisely**, because it cannot. That is
not a defect in the Jimple route, and switching to ASM's `SourceInterpreter` does not fix it —
`SourceInterpreter.ternaryOperation` returns `null` for array stores and
`SourceInterpreter.binaryOperation` attributes an array load's result to the `AALOAD`
instruction itself. It models the operand stack and locals; the heap is invisible to it too.

At runtime the problem evaporates. There is one concrete array with one concrete identity and
one concrete index. Aliasing is an artifact of choosing to analyse statically.

## Why not "log reads/writes and join offline"

JVM bytecode is a stack machine. `ISTORE 3` encodes only its destination; it pops one untagged
word and has no operand naming where that word came from.

```
int c = a + b;     ILOAD 1        // push a
                   ILOAD 2        // push b
                   IADD           // pop 2, push 1   <- the link to slots 1,2 is lost here
                   ISTORE 3       // pop 1, store to slot 3
```

A probe on `ISTORE 3` can `DUP` and log `slot 3 = 7`, but cannot observe that the 7 came from
slots 1 and 2. A read/write log is therefore not joinable on its own — the missing edge is
*write → the reads that produced the stored value*.

Tagging values instead of stack positions does not work either: a side
`IdentityHashMap<Object, Label>` handles references, but primitives cannot be tagged, since the
`int` 7 is indistinguishable from any other 7. The label must live on the **stack position**.

## Architecture

Per thread, a stack of `ShadowFrame`. Each frame holds a label array for locals and a label
stack mirroring the operand stack. Instrumentation inserts a probe before each instruction that
applies that instruction's transfer rule to the shadow side.

### Decision 1 — mirror slots, not values

`DUP2` duplicates two category-1 values *or* one category-2 value (long/double); `POP2`
likewise. With a **slot-granular** shadow stack both are "operate on the top two slots" —
identical, and every `dup`/`pop`/`swap` variant becomes a pure slot manipulation requiring no
type information. A value-granular stack would force a static type analysis purely to
disambiguate `DUP2`. Longs and doubles occupy two shadow slots, the second a continuation
marker.

### Decision 2 — a label is a node id in a provenance DAG

Not a taint set. A taint set answers *whether* the source reached the sink; a DAG answers *how*.
Each value-producing probe mints a node and edges to its input labels, then pushes the new
node's id. The emitted graph therefore **is** the provenance structure — the join happens in
flight, by construction, and the query is backward reachability from a single node id.

Node payload: `op`, class, method, line, bytecode instruction index, and for heap operations the
concrete `arrayId`/`index` or `objectId`/`fieldSig`.

### Decision 3 — an in-memory arena, not a per-instruction event stream

The DAG lives in parallel `int[]` columns (op, line, instruction index, input labels); a label is
an index into that arena. Serialisation to NDJSON happens once, at the end.

This is a performance decision. Shadow stack manipulation is an `int[]` and a pointer —
nanoseconds. String formatting and buffered IO per executed instruction is not, and would
dominate everything else.

Tradeoff: memory is one node per value-producing instruction *executed*, unbounded in a
loop-heavy program. Acceptable for a JUnit fixture; a real limit for anything larger. A
consequence worth having: the provenance query can run in-process.

### Decision 4 — moves do not mint nodes

`ILOAD`, `ISTORE`, `DUP`, `SWAP` produce no value; they move a label. No node, no edge, just a
slot copy. Only genuinely value-producing operations mint a node: arithmetic, heap reads, call
results, constants. This removes most probes from the allocating path.

Local variable *names* are still needed for the query. They are recorded as separate, cheap
binding records (`local name` ↔ `label` at a given instruction index), not as a node per store.

### Decision 5 — the heap is a shadow map

`(arrayId, index) → label` and `(objectId, fieldSig) → label`, keyed on identity, weak-keyed to
avoid retention. A store probe writes the label; a read probe fetches it. No aliasing question
arises.

An array load's provenance includes the **index expression's** label as well as the cell's — the
value read genuinely depends on which index was read.

## Call boundaries

The caller cannot write into the callee's shadow frame: it does not yet exist, and under virtual
dispatch the caller does not know the target. Instead, a per-thread **baton**.

- The invoke probe pops N shadow slots (receiver + descriptor arity) into the baton.
- The callee's entry probe drains the baton into its shadow locals.
- The callee's return probe stashes the top label; the caller's post-invoke probe pushes it.

Identical for static, virtual, and interface dispatch.

The baton carries its expected target signature. A callee whose entry finds a stale baton treats
its parameters as fresh roots rather than binding unrelated labels — degrades, does not corrupt.

### Uninstrumented callees — the one approximation

If the target class does not match the agent's prefix patterns, no entry probe fires and the
baton is never consumed. The invoke probe decides this statically and applies a **summary rule**:
the result is a new node with edges to every argument label.

Two rules make the imprecision visible rather than silent:

- Summary nodes are marked `op: "summary"`, so a provenance chain shows exactly where it stopped
  being exact.
- Heap writes inside uninstrumented code are invisible (`list.add(x)` writes an `Object[]` never
  seen). A later read of such a cell emits an explicit `unknown` node. It is never silently
  dropped.

`invokedynamic` and lambdas take the summary path in phase 1.

## Synchronisation and the primary gate

The failure mode that matters is the shadow stack silently desyncing from the real one, which
produces confident and wrong provenance. Sources of desync: exception unwinding (the real
operand stack is cleared and a handler entered), `athrow`, and uninstrumented callees. Branch
merges are safe — the verifier already guarantees equal stack depth on all paths into a merge
point.

Exception handlers therefore reset shadow depth to zero and push a label for the exception
object.

**The gate:** run ASM's `Analyzer<BasicValue>` at *instrumentation* time to compute the expected
stack depth at every instruction, bake that constant into each probe, and assert it against the
live shadow depth at runtime.

This is an independent oracle. It derives from ASM's own verifier-equivalent model, not from our
transfer rules, so it cannot share their assumptions. It fails loudly on the first desync rather
than corrupting the graph quietly.

Per the repo's verification rules, this gate must itself be proven capable of failing: corrupt
one transfer rule deliberately and confirm it trips.

## The experiment fixture

A subject class routes a source through deliberately different mechanisms — arithmetic, an array
cell, a field, and a method call — and carries **negative controls**: a decoy array cell, an
unrelated local, and an untouched field. These must be *absent* from the sink's provenance.
Without them the test proves only that the tracker over-approximates enthusiastically.

Compiled with `-g`, so store probes can read local variable names from the LocalVariableTable and
the query is human-usable: *provenance of local `b` at `Subject::run` line 27*.

## Verification

A passing suite is not evidence. Specifically:

- The depth invariant is the primary gate, and is validated by deliberate corruption (above).
- Negative-control assertions are validated by moving the source into the decoy cell and
  confirming they then fire.
- Slice assertions report population, not just membership: `0 decoys / N nodes walked`.
- The end-to-end test runs the real agent over real compiled bytecode, not hand-written event
  fixtures.

## Performance

Roughly 5–20× slowdown, dominated not by shadow bookkeeping but by an `INVOKESTATIC` between
every instruction: 2–3 extra bytecodes each, and — the larger effect — opaque side-effecting
calls everywhere defeat inlining, escape analysis, register allocation and loop optimisation. The
instrumented method runs at roughly interpreted quality regardless of JIT.

This rules the tool out as anything but an experiment.

## Scope

Own code only: locals, fields, arrays, and calls between instrumented classes. JDK collections
and `String` operations take the summary path. Extending to JDK call summaries is deliberately
out of scope and would be a separate spec.

## Units of work

Independently committable, in order. Each carries its own tests, written first.

1. **Fixture + JUnit test.** The subject class and a plain test exercising it. No agent. Establishes
   the subject and the expected computed value.
2. **Shadow core.** Frames, slot-granular stack, label arena, binding records, NDJSON dump, and the
   depth-invariant gate. Coverage limited to constants, local load/store, arithmetic, and return —
   straight-line methods only.
3. **Arrays.** `xASTORE`/`xALOAD` and the `(arrayId, index)` shadow heap.
4. **Fields.** `GETFIELD`/`PUTFIELD`/`GETSTATIC`/`PUTSTATIC` and the `(objectId, fieldSig)` shadow heap.
5. **Call boundaries.** Baton, parameter binding, return values, summary rule, `unknown` nodes.
6. **Control flow.** Branch merges, exception handler resync, `athrow`.
7. **Query tool.** Backward reachability from a named sink to the source chain, in Python, matching
   the existing pipeline conventions.

## Relationship to the existing agent

This is a new mode in the existing `logging-agent`, not a new agent. `LoggingAgent` already
provides the transformer, `TracePatterns` class filtering, the per-thread depth counter, the
re-entrancy guard, the file sink, and the JSON emitter. What it lacks entirely is any read/write
instrumentation — there is no `visitVarInsn`, `visitFieldInsn`, or array load/store hook today.
