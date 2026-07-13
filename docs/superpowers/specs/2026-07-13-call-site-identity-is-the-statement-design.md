# A Call Site Is an Invoke Statement, Not a (Callee, Line) — Design

**Date:** 2026-07-13
**Status:** Approved for planning
**Closes:** `java-bytecode-tools-68t`, `java-bytecode-tools-rmy`
**Deliberately out of scope:** `java-bytecode-tools-eit` (should unreachable calls exist at all?)

## Problem

We recently made the call site the unit of the model. We identified it by `(callee, line)`. That is
the wrong identity, and it costs two things.

### 1. Call sites collapse (`68t`)

`CallGraphBuilder` accumulates lines into a `TreeSet<Integer>` per `(caller, target)`. Two invokes of
the same target on the *same source line* are therefore one call site.

**Measured on jdtcore: 7,906 call sites lost.** Same callee, same line, different invoke statements.

The `children` schema has no field that could tell two such children apart — they serialise
identically — so this is a limitation of the representation, not a bug in the accumulation.

### 2. The drilldown edge's source block is guessed (`rmy`)

`ForwardTracer.buildMethodCFG` hangs each drilldown edge off `findBlockForLine(blocks, csLine)` — the
**first** block containing that line. Several invokes routinely share one line across *different*
basic blocks:

- for-each headers (`list.iterator()`, `it.hasNext()`, `it.next()` — one line, three blocks)
- `while (it.hasNext())`
- short-circuit `||` / `&&`, ternaries

For all of those, every edge hangs off the first such block. This is a smaller instance of the
fabricated-location problem the previous change set out to delete, and it violates the project's own
rule:

> **Pass decisions through data, don't re-derive downstream.** Don't re-detect via fragile lookups.
> — `CLAUDE.md`

`CallGraph.Call.getInvokableStmt()` knew the exact statement — hence the exact block. We carried only
the line.

**Both problems have one cause: we carried the line when we should have carried the statement.**

## The identity: the statement id

`StatementIdIndex.globalId(stmt)` already assigns `<sig>#sN` to every statement, by walking
`getBlocksSorted()`.

Four things verified before this design was written:

| assumption | result |
|---|---|
| stmt ids are identical across **independent** JavaViews (buildcg and cfg-index are separate processes) | **0 mismatches** across 15,165 methods |
| `Call.getInvokableStmt()` resolves to an id | **169,920 of 169,928** |
| the ids without a match are exactly the unreachable ones | **8** — and they are the 8 with no block |
| added cost to `buildcg` | **+267 ms** on a 16.5 s run |

**The DuckDB path already uses this identity.** `StatementRowExtractor` builds `stmt_id` from
`StatementIdIndex.create(method)`, and the `invocation` table is keyed `(stmt_id, target_sig)`. So
this change does not invent a model — it makes the JSON path agree with the one that was already
right, and makes the JSON/DB equivalence test compare like with like.

A statement with no block has no id. **"Has no stmtId" and "is unreachable" are the same fact** —
which is what makes the edge case fall out for free rather than needing a special rule.

## Design

### 1. `callsites` carries the statement

```diff
- "callsites": { "<caller>": { "<callee>": [10, 20] } }
+ "callsites": { "<caller>": { "<callee>": [ {"stmtId": "<sig>#s5", "line": 10}, ... ] } }
```

One entry per invoke statement. The callee-keyed map is preserved, so consumers can still look up by
callee.

`line` is kept even though `stmtId` implies it: `cfg-ui` and `calltree` read `callsites` directly and
must not need a statement table to get a line. Self-contained beats normalised here.

An unreachable call site is `{"line": 1066}` with **no** `stmtId`.

`CallGraphBuilder` builds one `StatementIdIndex` per caller and maps each `Call.getInvokableStmt()`
through it. `collapseCallsiteBridges` must merge call-site *entries*, not lines.

### 2. `children[]` gains `callSiteStmtId`

Without it, two invokes of the same callee on one line produce byte-identical children — exactly the
limitation `68t` records. With it, every child is self-identifying.

Omitted for an unreachable call site (it has no id).

### 3. The drilldown edge's block comes from the statement

`findBlockForLine` is **deleted**. The source block is the block whose `stmts[]` contains that
`stmtId` — exact, not searched by line.

A call site with no `stmtId` yields a child but no ref block and no drilldown edge, exactly as today.
The invariant stays **`drilldown edges <= children with a line`**.

### 4. The DuckDB path emits `callSiteStmtId` too

`cfg_root.py`'s `--db` path already selects per `invocation` row and already has `stmt_id`. It emits
it, so both paths carry the same identity and the equivalence test becomes load-bearing for this
property.

## Consumers — all must land in ONE commit

An all-tests pre-commit hook gates every commit on the **full Java + Python + E2E** suite. A breaking
schema change therefore cannot be split across commits. (This has been learned the hard way twice.)

| file | change |
|------|--------|
| `CallGraphBuilder.java` | build `callsites` entries with `stmtId`; bridge collapsing merges entries |
| `CallGraphJsonWriter.java` | serialise the new shape |
| `ForwardTracer.java` | `CallSite` carries `stmtId`; `buildMethodCFG` takes the block from it; `findBlockForLine` deleted |
| `DiscoveryResult.java` | `CalleeEntry` carries `callSiteStmtId` |
| `cfg_root.py` | `--db` path emits `callSiteStmtId` |
| `callsite_compat.py` | `first_line` reads a list of entries |
| `calltree.py`, `jspmap.py` | consume via the shim (behaviour preserved — they are a (caller, callee) edge model and have nowhere to put a second call site) |
| `ui/cfg_lookup.py` | index per entry, using `entry["line"]` |
| `docs/tools/buildcg.md`, `docs/tools/cfg-index.md` | the new schema |

## The verification gate must change too

The previous gate compared `(caller, target, line)` triples. It is **structurally blind to this bug**:
it reported exact set equality (161,821 = 161,821) while 7,906 call sites were collapsing.

New gate, against SootUp's call graph as ground truth:

1. **Identity:** the set of `(caller, target, stmtId)` emitted by cfg-index equals the ground-truth
   set exactly. Expect **169,920**, up from 161,821.
2. **Block correctness:** every drilldown edge's `fromBlock` is the block **containing** that
   statement — not merely a block containing its line. This is the assertion the old model could not
   make.
3. `buildcg` and `cfg-index` remain byte-identical across fresh runs.

Supporting tests:

- a callee invoked twice **on one line** yields **two** children with distinct `callSiteStmtId`s
  (the fixture needs such a method — add one; none exists today, which is why this went unnoticed)
- a for-each header (several invokes, one line, different blocks) produces drilldown edges from
  **different** blocks (the fixture has no loops at all — add one)
- JSON and DuckDB paths agree on `callSiteStmtId`

## Non-goals

**Whether unreachable call sites should exist at all** (`java-bytecode-tools-eit`). Those 8 statements
live in code that can never execute, yet still contribute to `callees` and therefore to reachability.
Excluding them is a **semantic** change (what counts as a call), not a representational one.
Conflating it with an identity fix would make both hard to verify. Kept as-is: child with a line, no
`stmtId`, no ref block, no edge.
