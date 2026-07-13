# The Call Site as the Model's Unit — Design

**Date:** 2026-07-13
**Status:** Approved for planning

## Problem

The model's unit is the **(caller, callee) pair**. It should be the **call site**.

### What the output actually says today

Measured against SootUp's own call graph as ground truth, on jdtcore, with the current code (i.e.
*after* the determinism fix and *after* `--call-graph` was made mandatory):

| | count |
|---|---|
| children emitted, checked against ground truth | 74,626 |
| **`callSiteLine` is flat wrong** — names a line where that call does not happen | **4,296 (5.8%)** |
| **real call sites dropped entirely** — no child, no ref block, no drilldown edge | **45,384** |

A concrete falsehood:

```
caller  : Scribe.printNextToken(int, boolean)
callee  : AbortFormatting.<init>(...)
reported: line 1322
ACTUAL  : line 1326
```

There is no call to `AbortFormatting.<init>` on line 1322. cfg-index says there is.

And 45,384 of roughly 120,000 call sites — **38%** — never appear in the output at all. Not
mis-attributed: absent. In `cfg-ui`, those calls have no hyperlink.

**This is not the nondeterminism bug.** That one (fixed: `getNodes()` -> `getStmts()`) was about
statement order leaking into derived data — same input, a different answer each run. This is the
model being unable to *hold* the answer at all: same input, the same answer every run, and 5.8% of
it false while 38% of the call sites are missing. Fixing the first could never have fixed this.

### Why — the underlying shape

The relation between call sites and targets is **many-to-many** (jdtcore, 169,928 call edges):

| | count |
|---|---|
| invokes resolving to **more than one target** (1:N — virtual/interface dispatch) | 19,711 |
| (caller, target) pairs called from **more than one line** (N:1) | 24,418 |
| call edges whose statement carries **no line info** | 1,142 |

The model flattens that to a pair holding a single line.

### Loss 1 — many call sites collapse to one

`CallGraphBuilder` records `callsites.computeIfAbsent(caller).putIfAbsent(calleeSig, line)` — a map
keyed by callee, so exactly one line survives per pair. (And `putIfAbsent` runs inside a **parallel
stream**, so *which* line survives is a race: `buildcg` is nondeterministic in this dimension today.)

`DiscoveryResult.CalleeEntry(signature, classification)` has nowhere to put a line even if one were
kept, and `buildMethodCFG` iterates *callees*, not call sites — so it emits one child, one ref block
and one drilldown edge per callee, no matter how many times the method calls it. That is the 45,384.

A method calling `foo()` on lines 10 and 20 therefore produces one child, at line 10. The call at
line 20 gets **no ref block and no drilldown edge**, silently. In `cfg-ui` — whose
`load_callgraph_index` builds a `(caller_class, caller_method, line) -> [callees]` index, i.e. it is
*already asking* "what is called at line N?" — that call simply has no hyperlink.

### Loss 2 — the two maps do not share a key space

- `callees` holds **CHA-resolved implementation** signatures: `<CovConcreteDao: String lookup(String)>`
- `callsites` holds **declared invoke** signatures from bytecode: `<CovBaseDao: Object lookup(String)>`

**11 of 18 fixture callers disagree** (covariant returns, inherited methods, interface dispatch). You
cannot look up a callee's line in `callsites` using its `callees` signature.

That is why `StmtAnalyzer.findCallSiteLine` exists. It is not sloppiness — it is a **name-based join
across two incompatible key spaces**:

```java
// Exact match attempt
... .findFirst()                                        // first match wins, order-dependent
// Fallback: match by method name only (interface->impl dispatch)
... .anyMatch(call -> call.endsWith("." + callee.methodName()))   // ANY receiver of that name
```

A name-only join is what produces the 4,296 flat-wrong lines. It finds *some* call with a matching
method name earlier in the method and reports that line — which is how `AbortFormatting.<init>` is
reported at line 1322 when the only call to it is at 1326.

### Note: `--call-graph` is now mandatory, and that simplifies this

When this spec was first written, `cfg-index` had two callee providers: the call graph
(CHA-resolved signatures) and an on-demand bytecode walk (declared signatures). Reconciling them was
a large part of the design.

That is gone. `--call-graph` is now **required** (commit `33a95a7`), the on-demand fallback is
deleted, and `BytecodeTracer.computeCallees` with it. There is **one** provider and **one** signature
space.

So the fix no longer has to reconcile anything. It only has to stop throwing away what
`CallGraph.callsFrom()` already hands over.

### The information was never missing

`FrameBuilder.buildFlatFrame` holds the exact `(line, MethodSignature)` pair at the moment it
extracts the invoke, then degrades it to a `"Class.method"` string. `findCallSiteLine` later tries to
recover the line by string-matching that back. This violates the project's own rule:

> **Pass decisions through data, don't re-derive downstream.** If a decision was made upstream, attach
> it to the data. Don't re-detect via fragile lookups. — `CLAUDE.md`

## Two facts that settle the design

**1. SootUp already pairs the resolved target with its call site.**

```java
CallGraph.callsFrom(caller) -> Set<Call>
    Call.getTargetMethodSignature()   // the RESOLVED target  (callees' key space)
    Call.getInvokableStmt()           // the invoke statement (hence the LINE)
```

`CallGraphBuilder` does not use this. It uses `callTargetsFrom()` (method-level, discards the
statement) and *separately* walks statements to build `callsites` with declared signatures. That is
exactly how the two key spaces drifted apart.

**2. The correct model already exists — in the DuckDB index.**

The `invocation` table is keyed `(stmt_id, target_sig)` — per call site. And `cfg_root`'s `--db` path
then *deliberately discards* it to match the lossy JSON:

```python
# "Return unique in-scope callees in first-invocation-ordinal order"
rows = con.execute("SELECT i.target_sig, s.block_id FROM invocation i "
                   "JOIN statement s ON s.stmt_id = i.stmt_id "
                   "WHERE s.method_sig = ? ORDER BY s.ordinal", [sig])
seen: set[str] = set()      # <-- throws the call sites away
```

So this change does not invent a model. It brings the JSON in line with the one the DB already has,
and lets `cfg_root --db` stop degrading itself.

## Design

### 1. `CallGraphBuilder` — record call sites from `callsFrom()`

Stop walking statements separately. For each caller, iterate `cg.callsFrom(caller)` and key the line
by the **resolved** target:

```java
for (CallGraph.Call call : cg.callsFrom(callerSig)) {
  String target = call.getTargetMethodSignature().toString();      // same space as `callees`

  // The target ALWAYS enters `callees` -- reachability must not depend on line info.
  callees.computeIfAbsent(callerSig, k -> new LinkedHashSet<>()).add(target);

  // ...but only call sites with real line info enter `callsites`.
  int line = stmtAnalyzer.stmtLine(call.getInvokableStmt());
  if (line <= 0) continue;                                          // see Edge cases
  callsites.computeIfAbsent(callerSig, k -> new ConcurrentHashMap<>())
           .computeIfAbsent(target, k -> new TreeSet<>())           // SORTED -> deterministic
           .add(line);
}
```

`TreeSet` removes the `putIfAbsent` race: the line list is complete and sorted, so `buildcg` becomes
deterministic in this dimension.

**Both maps are derived from the same `callsFrom()` walk**, which is what guarantees they share a key
space. The only asymmetry is the line filter: a target whose call sites *all* lack line info appears
in `callees` but has **no entry** in `callsites`. Consumers must read a missing `callsites` entry (or
an empty list) as *"this callee is called, but we do not know where"* — not as *"this callee is not
called"*.

The `callees` -> `callsites` join is therefore **onto but not total**: every `callsites` key is a
`callees` member, but not every `callees` member has a `callsites` entry.

**Schema change:**

```diff
- "callsites": { "<caller>": { "<callee>": 10 } }
+ "callsites": { "<caller>": { "<callee>": [10, 20] } }
```

Keyed by the resolved target, so it joins `callees` exactly. No name matching.

### 2. `CalleeEntry` carries the line

```diff
- public record CalleeEntry(String signature, Classification classification) {}
+ public record CalleeEntry(String signature, Classification classification, int callSiteLine) {}
```

The callee provider's type changes from `Function<String, List<String>>` to
`Function<String, List<CallSite>>`, where `CallSite` is `(String signature, int line)`. It reads the
line lists straight out of `callsites` — there is only one provider now, so there is nothing to
reconcile.

### 3. `buildMethodCFG` — one child, ref block and drilldown edge **per call site**

`children[]` may now contain the same `methodSignature` more than once, each with its own
`callSiteLine`. Field **types are unchanged** (`callSiteLine` stays an `int`); only cardinality
changes.

```json
"children": [
  {"method": "foo", "methodSignature": "<C: void foo()>", "callSiteLine": 10, "ref": true},
  {"method": "foo", "methodSignature": "<C: void foo()>", "callSiteLine": 20, "ref": true},
  {"method": "bar", "methodSignature": "<C: void bar()>", "callSiteLine": 15, "ref": true}
]
```

The drilldown edge for each call site originates from the block containing **that** line.

### 4. Delete `findCallSiteLine` and `resolveCallSiteLine`

Nothing to re-derive. The `endsWith` name-match fallback goes with them.

### 5. `cfg_root --db` stops de-duplicating

Remove the `seen` set. The `invocation` table already carries one row per call site; emit one child
per row.

## Edge cases

**Statements with no line info (1,142 on jdtcore).** Synthetic, bridge and compiler-generated
statements have `line <= 0`. Keep the callee as a child — reachability matters — with `callSiteLine`
**omitted**, and emit **no drilldown edge** for it. Today `buildMethodCFG` falls back to
`firstBlockId(blocks)`, which hangs the edge off an arbitrary block: a fabricated location. Emitting
nothing is honest; emitting a wrong line is not. Log the count at INFO.

**Bridge methods.** `collapseCallsiteBridges` currently rewrites `callsites`, redirecting callers past
bridge methods via `redirected.putIfAbsent(real, line)`. It must be updated to merge **line lists**
rather than overwrite a scalar.

**Lambdas.** A lambda body compiles to a synthetic method (`lambda$m$0`) whose statements carry the
*enclosing* method's source lines, so `Foo.m` and `Foo.lambda$m$0` can both claim line 42. This is
safe: every consumer keys by `(class, method, line)`, never `(class, line)`. No change needed — noted
so nobody "fixes" it.

**Two invokes on one line.** `foo(bar())` puts two call sites on line 10. Both children get
`callSiteLine: 10` and both drilldown edges originate from the same block. Correct, and the schema
does not need to distinguish them.

## Blast radius

| consumer | effect |
|---|---|
| `cfg_root.py` | DFS dedups by signature — reachability unaffected. `--db` path *simplifies* (drop `seen`). |
| `ui/cfg_lookup.py` | One-line change: `for callee_sig, lines in ... for line in lines`. **Gains** the missing hyperlinks. |
| `xtrace_slice.py --expand-refs` | Inlines a callee once **per call site**. Correct — two call sites are two distinct points — but output grows. |
| `calltree_print.py`, `calltree.py` | Show a callee once per call site. Correct; looks like a regression to anyone who normalised the old behaviour. |
| `prolog_extract.py` / factbase | One fact per call site rather than per pair. Strictly better. |
| `db_index/*`, `jspmap.py` | Read `callsites`; must handle a list value. |
| DuckDB `invocation` table | **No change** — already per call site. |

## Non-goals

**The `--call-graph` / no-`--call-graph` divergence — RESOLVED, no longer a non-goal.**
When this spec was written the on-demand provider silently under-approximated the program (it read
declared invoke targets, so every interface call dead-ended at the abstract declaring type; 15 of 55
fixture methods saw a different callee set). Rather than carry that into this design, `--call-graph`
was made **required** and the fallback deleted (`33a95a7`). This spec now assumes a single provider.

**Determinism of the other 7 `getNodes()` call sites.** Out of scope; tracked separately.

## Testing

The correctness gate is that the model can now express what it previously could not:

- **A callee called from two lines yields two children**, with distinct `callSiteLine`s, two ref
  blocks, and two drilldown edges originating from the blocks containing those lines. The fixture
  needs a method that calls the same target twice — add one if absent.
- **An invoke resolving to two targets yields two children**, both with the same `callSiteLine`.
- **`callsites` keys are a subset of `callees`**: every key of `callsites[caller]` is a member of
  `callees[caller]`. (Not the converse — a callee whose call sites all lack line info has no
  `callsites` entry; see Edge cases.) This is the property whose absence made `findCallSiteLine`
  necessary; a test pins it so the two key spaces cannot drift apart again.
- **`buildcg` is deterministic**: two fresh-JVM runs produce byte-identical `callgraph.json`.
- **Line-less call sites**: a callee reachable only through a `line <= 0` statement appears as a
  child with no `callSiteLine` and contributes no drilldown edge.
- **No regression in reachability**: the set of methods in a rooted `cfg-index` is unchanged by this
  work (children multiply; the *set* of distinct callees does not).
- End-to-end: `cfg-ui` renders a hyperlink for **both** call sites of a doubly-called method — the
  bug that motivated this.
