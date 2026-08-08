# Trace Explanation — folded execution narrative over source CFGs

**Date:** 2026-08-08
**Status:** design only — no implementation

## Problem

A test exercises a large amount of functionality. The `logging-agent` captures the full runtime
trace with source-line linkage. We want to understand **what the flow did**, not what each method
computed, and not by reading the trace.

Two obvious artifacts both fail:

- **Coverage overlay** — collapse the trace to the set of touched lines and fatline the matching CFG
  blocks. Discards order, repetition and recurrence, which is most of what a trace is. A static
  artifact wearing dynamic paint.
- **Unrolled diagram** — one subgraph per invocation, one per loop iteration. This does not explain
  the trace; it *is* the trace, redrawn larger.

The wanted artifact is a **structured narrative**: the source's own nesting, with execution folded
onto it. `loop → if X then jump to end, else do ABCD 1000 times → loop end → continue`. Rolled,
semantic, no bytecode noise.

## Existing infrastructure

Most of the substrate exists and is reused rather than rebuilt:

- **`java-src-cfg`** builds a per-method source CFG from tree-sitter, with blocks carrying
  `{line, text}` and `T`/`F`-labelled edges. Contiguous straightline statements already collapse
  into one block: `_build_stmts` keeps `current` across simple statements, and `_join` returns the
  single exit unchanged rather than opening a new block.
- **`logging-agent`** emits NDJSON `enter` / `exit` / `trace` / `branch` / `throw` events with
  `cls`, `m`, `l`, `depth`.
- **`calltree`**, **`xtrace-semantic`** and the `*-to-dot` renderers establish the repo pattern:
  tools emit JSON, rendering is a separate tool.

Two gaps, both addressed below: the agent discards identity it already holds, and the CFG discards
loop/if/switch structure it already knows.

## Findings that shaped the design

**Bytecode `taken` is not source `T`.** javac routinely inverts conditionals — `if (x > 0)` compiles
to `IFLE` jumping over the then-block — so the branch events' `taken` flag is frequently the
opposite of the source edge label. Source-level direction is derived from region structure and the
observed step sequence, never from the branch flag.

**One source line maps to many blocks.** Conditions get their own block, ternaries expand to
diamonds, and short-circuit operands split with a deliberate skip edge. `if (a && b)` on line 42
produces two condition blocks both reporting line 42. Fatlining every block claiming line 42 would
assert that `b` was evaluated when a false `a` skipped it — destroying the exact fact the split was
built to record. Resolved by the agent emitting `site` (see below).

**Loop and if structure is discarded by the CFG builder.** The only `add_region` calls in
`java_src_cfg.py` are `try`, `catch:<Type>` and `finally`. The builder dispatches on
`while_statement` and then throws the fact away. Recovering it downstream via dominators and
back-edge detection would re-derive what was known for free, and cannot distinguish `while` from
`for` from `do-while`, which all produce the same block shape.

**Loop nesting cannot come from the agent.** In bytecode a loop is a backward jump; the source
construct is gone. Structure is a source fact. The split is therefore clean: **the agent supplies
identity and linkage; the source supplies structure.** Neither guesses.

## Architecture

Four units in dependency order. Only unit 3 knows about both traces and CFGs; the others each know
about exactly one thing, which is what keeps the fold rules changeable without touching the agent or
the parser.

### 1. Agent: identity and linkage

Three field additions and one new probe. Output stays NDJSON, so existing consumers are unaffected.

| Addition | Removes the need to infer |
|---|---|
| `desc` on `enter` / `exit` | Overload identity. The weaver has the descriptor at `visitMethod` and currently drops it. Also gives lambdas their real bytecode identity (`lambda$process$0`). |
| `file` from the `SourceFile` attribute | Source-root discovery, and the failure mode where two same-named classes resolve to the wrong file. |
| `site` on line events | Which of several same-line blocks ran — the `&&` / `\|\|` case above. |
| `call` event at each call site: `{line, site, targetOwner, targetName, targetDesc}` | Caller→callee linkage, currently inferred from "last line before the callee's `enter`", which cannot order the two calls in `f(g(x))`. |

The `call` probe is *simpler* than the Mode 7 hook already implemented: owner, name and descriptor
are compile-time constants, so it is four `LDC`s, two `SIPUSH`es (line and `site`) and an
`INVOKESTATIC` emitted before the call, with the operand stack untouched. Mode 7's pop/box/rebuild dance exists solely to obtain
argument values, which a call event does not need.

`site` is the only item that cannot be added retroactively. Every other gap can be filled by
re-running a static tool over the same trace; a missing site means re-running the program.

**Amendment: `site`, not `bcOffset`.** This design originally called for a true bytecode offset. A
spike found `Label.getOffset()` throws `IllegalStateException` during a `ClassReader`-driven visit —
labels are unresolved while the class is being streamed — so a real offset is unobtainable without
moving the transformer to ASM's tree API. `site` replaces it: a per-method monotonic probe ordinal,
counted from 0 at the start of each method and shared between line and `call` probes, so it is
unique within a method and meaningful only together with the enclosing method. It serves the same
purpose — a stable discriminator between several probes reporting one source line — with one
consequence to carry downstream: **`site` is bytecode order, not source order.** javac emits a
for-loop's condition after its body, so ascending `site` within a method does not imply ascending
source position, and nothing may sort by it as a proxy for source layout.

### 2. `java-src-cfg`: structural regions

Emit `loop:while` / `loop:for` / `loop:do` / `if` / `switch` regions alongside the existing three,
through the `add_region` mechanism already present.

Each region records its kind, its blocks, **and its role-tagged sub-parts** — a loop's header, body
and exit; an if's condition, then and else. A back edge alone cannot say which of those a block is,
and "if X is true jump to the end, else do ABCD" is a sentence about roles.

Source-derived regions are exact by construction: Java source loops are syntactically delimited and
always reducible, so there is nothing to infer.

### 3. The fold

Consumes the trace and the per-method CFGs; produces an annotated region tree as JSON. Owns every
judgement call.

**Build the walk.** One pass over the NDJSON with a frame stack. `enter` pushes a frame; line events
append `(line, site)` steps resolved to blocks; `call` records the pending call site;
`exit`/`throw` pops and attaches the finished frame to the caller's pending site. Result: an
invocation tree, each node carrying an ordered step list with children hanging off the call sites
that produced them. Nothing is discarded at this stage.

**Project onto regions.** Map each invocation's step sequence onto its method's region tree. A loop
region's iteration boundaries are the re-entries of its header block; an if region records which arm
ran. Block-level steps become semantic decisions here.

Steps resolve by **following CFG successors from the block execution is currently in**, never by a
global line lookup: several blocks can report one source line, so `line -> block` is not a function
and any global match could claim a block ran that never did.

**Amendment: the projection consumes all three event streams, not just line steps.**

An earlier version resolved only `trace` (line) events and concluded that a one-line
`if (c) { f(); }` could not be settled — the condition and the arm share a source line, javac emits
a single `LineNumberTable` entry, so the arm's block never appeared in the resolved sequence. That
conclusion was wrong. It was an artifact of reading one of the three streams the agent emits.

- **`call` events** name the invoked method. Only the arm's block invokes `f`, so the call resolves
  the arm exactly. Verified on a real trace: the call appears on precisely the three iterations
  where the arm ran, and resolution reports `taken: ["then"]`.
- **`branch` events** settle even an arm with no call in it. The agent emits `targetLine` on each
  one — the source line control reaches when the jump is taken — so the projection reads the
  destination instead of assuming a polarity. That matters: javac's conditional jump leaves an `if`
  by jumping past its body but re-enters a `do { } while (c)` by jumping into it, so any fixed
  bytecode-to-source polarity rule is backwards for one of the two.

There is therefore no indeterminacy to report. A deterministic program over known source has a
definite path, and the projection resolves it. The one thing left to say is that a stream was not
captured: a construct reports `rejected input: true` only when no role of it was reached *and* the
invocation carried no branch events, which names `-Dlogging.agent.branch=true` as the fix.

**Sign bottom-up**, in one post-order pass:

```
sig(inv) = H( cls, method, desc,        // runtime identity
              exitKind,                 // normal | threw:<Type>
              [decision …] )            // ordered, one per region occurrence entered

decision(if)     = T | F
decision(switch) = armIndex | default
decision(try)    = none | caught:<Type>
decision(loop)   = ( bodyRan?, [runGroupSig …] )
decision(call)   = sig(child)  —  or the static target triple if the callee was uninstrumented
```

Deliberately **in**:

- **`cls` from the `enter` event, not the call site's `owner`** — the runtime class, so virtual
  dispatch is captured and `ArrayList.add` cannot fold with `LinkedList.add`. Folding across
  dispatch targets would be the most misleading thing this tool could do.
- **`exitKind`** — an invocation that threw is not the same shape as one that returned, even along
  an identical path up to the throw.
- **Uninstrumented callees** — no `enter` means no child signature, but the `call` event still names
  the target, so such calls remain distinguishable from each other.
- **Loop run *structure*** — the number and order of iteration groups. One group versus two is
  exactly the anomaly worth surfacing, so it must affect the signature.

Deliberately **out**:

- **Trip count magnitude.** Only a `bodyRan?` bit is included. With the count in the signature,
  `process(10 items)` and `process(11 items)` never fold, and since nearly every real loop is
  data-dependent, almost nothing would fold at all. The count becomes an annotation:
  *"trip count 10–11 across 2 invocations."* Zero-versus-nonzero is a shape difference and stays in;
  ten-versus-eleven is a magnitude and does not.
- Line numbers and `site` (implied by the decisions), `depth`, ordering index, and values.

Recursion terminates because `decision(call)` and `runGroupSig` both descend strictly over a finite
invocation tree.

**Fold into runs, not buckets.** Group *consecutive* iterations sharing a signature rather than
pooling all identical ones:

```
iterations 1-36   ABCD
iteration  37     ABXD
iterations 38-1000 ABCD
```

`999× ABCD, 1× ABXD` says only that an anomaly existed; the run form says where. The trace knows the
position and keeping it costs nothing — that positional fact is precisely what the rejected coverage
overlay would have thrown away.

**Degrade honestly.** A loop whose body accumulates state — a counter crossing a threshold, a cache
going warm — produces a different deep signature every iteration, so folding yields 1000 groups,
which is worse than no folding. When distinct groups exceed a configurable fraction of iteration
count (starting default: one half), fall back to the shallow, this-method-only grouping plus an
explicit count:

> `1000 iterations, all locally ABCD; 1000 distinct callee behaviours below.`

That sentence is true and useful. Emitting 1000 groups drowns the reader; folding them as though
uniform lies to them. The threshold is the one tuned number in the design and is a knob — there is
no evidence for a better value until it runs on a real trace.

### 4. The renderer

JSON tree → indented pseudocode. Pure formatting, no analysis. Text is primary: for "1000
iterations, one of them different", a line of text states it where a diagram needs a legend, and
nesting depth is the only visual dimension needed because nesting is the thing being shown. A DOT
renderer remains available later off the same JSON, following the existing `*-to-dot` split.

## Data flow

Run the test under the agent → NDJSON → read distinct `(class, method, desc, file)` tuples straight
off the `enter` events → build one CFG per tuple → fold → render.

The method set is **read, not discovered**: no call-graph walk, no hoping the static reachability
matches what actually ran. `file` comes from the class itself, so there is no source-root search.

## Failure modes

| Situation | Behaviour |
|---|---|
| Method exits before any line probe (empty body, throw during frame setup) | With `desc` on `enter`, identity no longer depends on the first line event. Yields an invocation with an empty step list, rendered as a bare call, not dropped. |
| Callee outside the instrumented prefix | No `enter`, so no child tree. The `call` event names the target. Rendered as an opaque leaf, explicitly marked uninstrumented rather than silently absent. |
| Truncated trace (SIGKILL loses the buffered tail) | Frames left on the stack at EOF are real and are rendered as unterminated. Silently dropping them would under-report exactly the crash being investigated. |
| Source file missing or out of sync with the bytecode | No CFG, so no regions. Falls back to a flat step list for that method, marked as such. Structure is never fabricated. |

## Testing

The test that matters: a fixture with a loop containing a branch where a specific iteration
diverges, asserting the output names iteration **37** — not merely that an anomaly exists.

Plus:

- **Dispatch** — one call site, two receiver types: must not fold.
- **Throw vs return** — identical path up to the exit: must not fold.
- **Trip-count difference** — same shape, different magnitude: must fold.
- **Accumulator loop** — must degrade to the shallow summary, not emit 1000 groups.
- **Truncated trace** — the unterminated frame survives into the output.

Every one must be seen failing before it passes. A fold that always folds and a fold that never
folds both satisfy a weak suite.

## Accepted limits

- **No values.** The trace carries no argument or field values, so two genuinely different
  computations that make identical decisions and identical calls fold together. The signature
  answers "same control flow", not "same computation". This is correct under the definition and
  must be stated wherever the output is read.
- **`&&` / `||` decomposition is deferred.** `site` is emitted so the data exists, but
  distinguishing short-circuit operands in the narrative is out of scope for this design.
