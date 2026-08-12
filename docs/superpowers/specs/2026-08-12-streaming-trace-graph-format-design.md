# Streaming Trace Graph Format — Nodes and Edges, One Per Line

**Date:** 2026-08-12
**Modules:** `trace_walk`, `trace_project`, `trace_fold`, `trace_narrate`, new `trace_stream`

## Problem

The trace pipeline's interchange format is a single nested JSON document: `{"sources": {...},
"roots": [...]}`, with each callee inlined at the call site that produced it. Every stage therefore
begins with `json.loads` of the whole thing and ends with `json.dumps` of a whole new copy.

On a 275MB, 2.17M-event trace from an unrelated production codebase this fails outright:

| Stage | Result |
|-------|--------|
| `trace-walk` | 24s, 2.9GB peak RSS, **2.67GB** output document |
| `trace-project` | killed after 8 minutes having produced nothing, 12GB of swap in use on a 16GB machine |

The failure is not the algorithm. It is that the format forbids processing anything smaller than
everything.

### The work is already local

`_project_invocation` (`trace_project.py:128`) reads exactly two things: that invocation's own
`body`, and `constructs[key]` for its own method identity. `trace_decide.py:219` narrows it further
— `decisions_for` looks only at body items with `what == "branch"`, plus body indices. It never
reads `callees`. Projection is a pure map over invocations with no cross-invocation flow at all.

`trace-fold`'s `signature` is the one genuine cross-invocation dependency, and it is strictly
bottom-up: a parent signs over its callees. A post-order stream satisfies it in a single pass.

## Goals

- Every stage's memory is bounded by the largest invocation, not by the trace.
- The tree structure remains **losslessly recoverable and queryable from the lines alone** — no
  sidecar index file, no separate manifest.
- `sql` and `hook` events, currently discarded, get a home.

## Non-goals

- **Parallelism.** One sequential streaming pass per stage. `trace-walk` handled 2.17M events in
  24s; compute is not the constraint.
- **Fusing `trace-project` into `trace-fold`.** Folding loop passes into runs as they arrive would
  make memory independent of trip count, but the measured peak (below) leaves three orders of
  magnitude of headroom, and it would cost the two stages their independent testability.
- **A sidecar offset index.** Consumers needing random access build one at runtime.

## Format

NDJSON. Two line kinds, discriminated by `n` (node) or `e` (edge). The same schema carries through
all three stages; they differ only in which fields are populated.

```json
{"n":"inv","id":42,"depth":3,"method":{"cls":"demo.Demo","method":"run","desc":"(I)V"},
 "file":"Demo.java","exitKind":"normal",
 "body":[{"what":"step","line":7,"site":0},
         {"what":"branch","line":7,"site":0,"taken":true,"targetLine":9},
         {"what":"call","line":8,"site":2,
          "target":{"cls":"demo/Demo","method":"add","desc":"(I)V"}}]}
{"e":"call","from":42,"to":40,"slot":2}
```

- **`body` keeps its call items but drops `callees`.** The `call` edge carries the linkage, and
  `slot` is the index of the call item within `from`'s `body`. Every edge's `slot` indexes a real
  body item; that invariant is what preserves *where in the execution* the callee happened.
- **Ids are assigned from 1**, so `0` is a usable "no such node" and no field is ever `null`.
- **The `sources` map dissolves into a per-record `file`.** Recoverable by collecting `(cls, file)`
  pairs. Safe in a single pass because the agent emits its `class` event when it transforms the
  class, which necessarily precedes any invocation of that class.
- Node kinds are open-ended: `inv`, `sql`, `hook` at present.

### Post-order is a guarantee of the file

A callee's node line, and the `call` edge naming it, both precede its caller's node line.

`trace-walk` gets this for free: a frame is complete exactly at its `exit` event, so it emits there,
and its children have all exited already. Every downstream consumer depends on the property and none
of them has to sort to obtain it. The invariant is tested, not assumed.

What each stage gets from it:

- `trace-project` needs nothing from it — it is a pure map.
- `trace-fold` reads each callee's signature from an id→signature dict populated before the caller's
  line arrives.
- `trace-narrate` renders parent-before-child, which post-order does not give it, so it scans the
  file once *without parsing* to build an id→byte-offset index, then seeks. A runtime index, not an
  artifact.

### What replaces what the nested document guaranteed

| Nested document provided | Replaced by |
|--------------------------|-------------|
| callee identity and position | `call` edge's `to` and `slot` |
| callee ordering under one call site | edge emission order, which is execution order |
| parent reachable from child | `e.from`; queryable directly with `jq` |
| `sources` map | per-record `file` |
| whole-document `json.loads` round-trip | `rehydrate` test helper reconstructing the nested form |
| one file per stage | unchanged — still one file per stage |

## `sql` and `hook` nodes

Both event kinds are silently discarded today: `EventKind` has no member for them, so `_event_of`
maps them to `OTHER` and `build_walk` ignores them. The sample trace carried 390 `sql` and 14 `hook`
events, all lost.

They become nodes, with a body item marking their position in execution order:

```json
{"n":"sql","id":57,"line":2430,"method":"prepareStatement","text":"select ..."}
{"e":"emits","from":56,"to":57,"slot":9}
{"n":"hook","id":58,"line":430,"target":"com/example/Base.process","payload":{"map":"Screen001"}}
{"e":"hooks","from":56,"to":58,"slot":11}
```

The corresponding body items are `{"what":"sql","line":2430}` and `{"what":"hook","line":430}`. The
payload lives on the node because SQL text can run to kilobytes and has no business inflating the
body a loop pass indexes into.

`hook`'s `payload` is whatever the user's hook constructed, per
`2026-08-06-agent-call-hook-design.md`; it is carried opaquely.

Attribution is to the innermost open frame, matching how `build_walk` already attributes `trace`,
`branch` and `call` events — it uses `stack[-1]` and ignores the event's own `depth` field. `sql`
events carry no `depth` at all, so this is also the only consistent choice.

`trace-narrate` renders them as their own lines. **They are excluded from signatures** in this
design: the signature is a control-flow identity, and SQL text is data. Recorded as an open question
below, because a hook payload naming a screen is arguably control flow.

## Signatures compose over signatures

`_call_shape` currently signs a parent over its children's **full shape tuples**. Streaming forces it
to sign over their **signature strings** instead.

The equivalence relation is unchanged: two parents match iff their children matched. The *values*
change, so every signature in the fixtures and in `docs/tools/trace-fold.md` is updated. The 16-hex
truncation now composes hash-of-hash, which raises collision probability from the already-accepted
truncation baseline.

## Memory

Peak is the sum of the bodies of all simultaneously-open frames. Measured over the sample trace in a
single pass:

| Measure | Value |
|---------|-------|
| invocations | 342,425 |
| largest single body | 250,093 items — a jar-scanning test fixture |
| largest body in non-test code | 18,020 items |
| **peak across all open frames** | **250,124 items** |
| max stack depth | 41 |

The deepest stack contributes almost nothing; one fat frame dominates. At roughly 250 bytes per body
dict that peak is ~60–80MB, against the ~25GB the nested format wants for the same trace.

`read_events` must also become a generator — it currently returns a tuple of all 2.17M parsed
events, which is a load-all defect one stage earlier than the format's.

## Testing

Each of these must be shown failing against the pre-change code or a deliberately broken variant
before it is trusted.

- **Losslessness.** A `rehydrate` test helper reconstructs the nested document from the lines; assert
  it equals the current nested output for the demo fixture. This makes "mechanically recoverable" an
  executable claim rather than a promise. Fails if any linkage field is dropped.
- **Post-order invariant.** For every `call` edge, `to`'s node line precedes `from`'s. Fails on a
  trace-walk that buffers and emits in entry order.
- **Streaming gate.** Feed `trace-project` an iterator that raises if a second record is pulled
  before the first output line is written. Fails the moment any stage regresses to load-all — which
  is the specific defect this design exists to remove, so it is the gate that matters most.
- **`sql`/`hook` capture.** A fixture trace containing both; assert the nodes exist, the edges name
  the right frame, and the `slot` indexes a body item of the matching `what`. The fixture must
  contain a `sql` event *between* two steps, or it cannot show that position is preserved.
- **Real input.** The full 275MB trace end-to-end through all four stages, which is the case that
  motivated this and the only one that exercises the memory claim.

## Blast radius

Established by grepping the schema's own key names — `exitKind`, `sourceMissing`, `distinctPasses` —
since format coupling appears as key names, not as calls.

Touched:

| Kind | Files |
|------|-------|
| code | `trace_walk`, `trace_project`, `trace_fold`, `trace_narrate`, new `trace_stream` |
| tests | `test_trace_walk` (488 lines), `test_trace_narrate` (465), `test_trace_fold` (312), `test_trace_project` (198), `test_pipeline_io` (86) |
| docs | `docs/tools/trace-{walk,project,fold,narrate}.md` |

Untouched, and worth stating so the change is not scoped wider than it is:

- `test_trace_decide` and `test_trace_ast` take body-item lists and source text directly. They never
  see a document, so the format cannot reach them.
- `README.md:232-235` are links to the tool docs; the descriptions stay true.
- `ui/`, `java/`, `prolog/` and `scripts/` do not read the schema.
- The `roots` key in `calltree*`, `ddg_format`, `frames_print` and `jspmap` belongs to those tools'
  own unrelated schemas. A grep for `roots` alone is misleading here; the three keys above are what
  actually identify a walk document.

### The pipeline has no end-to-end gate today

`test-fixtures/run-e2e.sh` does not exercise any `trace-*` tool. So the only thing standing behind a
format change is unit tests over hand-written inputs — and a fixture agrees with whatever shape was
written into it. The format commit adds the four stages to `run-e2e.sh`, driven by the existing
`demo` fixture classes, asserting the narrated output rather than merely that the tools exit zero.

## Commits

1. **`trace_stream.py` plus tests** — record and edge reading and writing, id assignment, the
   post-order invariant, and the `rehydrate` helper. Changes no existing tool.
2. **The format switch** — `trace_walk`, `trace_project`, `trace_fold`, `trace_narrate`, their tests,
   `sql`/`hook` nodes, the four tool docs, and the new `run-e2e.sh` coverage. One commit: a
   cross-stage schema change cannot be split without leaving the pipeline broken in between.

## Open questions

- Should a `hook` payload participate in signatures? A payload naming a screen is closer to control
  flow than SQL text is. Excluded for now; revisit when a trace makes the difference visible.
- Nothing in the pipeline currently emits `call` events for the sample trace — `opaque_call_patterns`
  matched no owners, so all 342k call sites are the synthetic fallback at `trace_walk.py:180` with
  `line 0` and an empty target. That is a capture-configuration matter, not a format one, but it
  caps what any output can say about call sites and should be fixed at the next capture.
