# cfg-index Rooted Mode — Design

**Date:** 2026-07-13
**Status:** Approved for planning

## Problem

`cfg-index` builds a full `MethodCfg` for **every** method in the project. `cfg-root` then
selects one root and keeps only the methods reachable from it. Everything else was built for
nothing.

Measured on jdtcore (1,255 classes, 15,165 methods with bodies, ~17s total):

| phase | time |
|-------|------|
| build JavaView | 13 ms |
| enumerate project classes | 375 ms |
| **build callee map** | **14.3 s** |
| pre-load method bodies | 0.0 s |
| CFG build + stream (10 threads) | 0.9 s |

A JFR profile (1,289 execution samples, full stack depth) attributes 1,142 samples to
`computeCallees`, and 1,118 of those to `SootMethod.getBody -> lazyBodyInitializer ->
AsmMethodSource.resolveBody`. `computeCallees` is not itself slow — it is simply the first thing
that touches every method body, so it absorbs the entire cost of SootUp's lazy body construction,
single-threaded. **~87% of the runtime is building method bodies.**

Replaying `cfg-root`'s DFS (follow `children` where `ref: true`) over that same index, using every
method in turn as the root:

| statistic | reachable methods | % of program |
|-----------|-------------------|--------------|
| mean | 40 | 0.26% |
| 90th percentile | 65 | 0.43% |
| 99th percentile | 678 | 4.5% |
| absolute worst root | 2,720 | 17.9% |

Even the worst root in the corpus needs under a fifth of the program. The typical root needs a few
dozen methods out of fifteen thousand.

## Goal

Add a rooted mode to `cfg-index`: given an entry point, discover only the methods reachable from
it and build CFGs only for those. Cost becomes proportional to the reachable set, with no
whole-program work anywhere in the path.

## Non-goals

- **Replacing whole-program `cfg-index`.** Its cost is amortised: build once, and any number of
  roots are then nearly free. The E2E suite relies on exactly this (one `cfg-index` in `setup()`,
  shared by every test). Rooted mode is a complement, for "one method out of a large codebase".
- **Parallelising body loading.** An experiment (parallel `getBody()` pre-load) cut runtime
  17.0s -> 12.1s but produced output differing from the serial baseline in 10,679 of 15,165
  methods. Whether the existing serial path is even deterministic run-to-run was not established.
  Treat parallel body loading as unsafe until that is resolved. Out of scope here.
- **Dropping the `TypeAssigner` body interceptor.** It is 66% of body-build cost (735 of 1,118
  samples) and cutting it takes 17.0s -> 5.0s, but it is **not** semantics-preserving: it changes
  `blocks` in 6,823 methods, `edges` in 4,936, `traps` in 293, and only 88.7% of methods keep
  identical `stmtId` lists (it inserts cast statements). `stmtId` is the join key for `cfg-root`,
  `xtrace-slice`, DDG, the DuckDB index and the Prolog factbase. Out of scope.
- Bounding the DFS (`--max-depth`, stop/allow filters). `--prefix` already bounds it. Revisit only
  if a real root proves unmanageable.

## CLI

Three new optional options on `cfg-index`:

| option | description |
|--------|-------------|
| `--from <fqcn>` | Entry-point class. When omitted, the whole-program path runs, unchanged. |
| `--from-method <name>` | Entry-point method name. Mutually exclusive with `--from-line`. |
| `--from-line <n>` | Any source line **within** the entry-point method. Mutually exclusive with `--from-method`. |

`--from` requires exactly one of `--from-method` / `--from-line`, mirroring `cfg-root`. Existing
options (`--cfg-output`, `--call-graph`) are unaffected.

`--from-line` uses containment, not the declaration line: `MethodResolver.resolveByLine` selects
the method *containing* the line (`findMethodsContainingLine`), and `cfg-root`'s `_matches_line`
does the same (`lineStart <= n <= lineEnd`). The two agree, so the same `--from-line` value can be
passed to both stages.

```bash
bytecode --prefix com.example. build/classes cfg-index \
    --from com.example.OrderService --from-method processOrder \
    --cfg-output rooted.json

cfg-root --input rooted.json --from com.example.OrderService \
    --from-method processOrder --output envelope.json
```

## Output

**Identical schema to whole-program `cfg-index`** — `{"refIndex": {"<sig>": <MethodCfg>, ...}}`,
no `trace` key — containing only the reachable methods. `cfg-root` consumes it unchanged, and
remains the single authority on the envelope, root matching, and the `--db` path.

The root is named twice (once to `cfg-index`, once to `cfg-root`). This is accepted: it keeps one
implementation of the envelope schema rather than duplicating `find_root_sig` /
`collect_reachable` / `build_envelope` in Java alongside the tested Python ones.

## Architecture

`ForwardTracer.writeCfgIndex` today fuses three concerns: build the callee map for all signatures,
pre-load all bodies, parallel-build and stream CFGs. Split it at the natural seam:

```
                       +-- WholeProgramDiscovery  (getProjectClasses + knownSignatures)
  discovery ----------->
                       +-- RootedDiscovery        (lazy DFS from an entry point)
                                 |
                                 v
                    DiscoveryResult + Map<String, SootMethod>
                                 |
                                 v
                          emit  (shared, unchanged)
                    pre-load bodies -> parallel buildMethodCFG -> stream JSON
```

`DiscoveryResult` and `Classification` already exist and are already used by `cfg-index`. `emit` is
today's code, lifted out. Both modes therefore share one output path and one schema.

### RootedDiscovery

Restores `discoverReachable` / `discoverDFS` / `classifyCallee`, deleted in `26bc22a`
(recoverable from `26bc22a^`), with three deliberate changes.

**1. Fully lazy classification — no `getProjectClasses()`, no `knownSignatures`.**

The whole-program path enumerates every project class and method to build a `knownSignatures` set,
purely to decide whether a callee is in-project. A rooted DFS does not need the set; it can decide
per callee:

```
classify(calleeSig):
    FQCN matches --prefix?     no  -> FILTERED
    resolves in the view?      no  -> FILTERED
    hasBody()?                 no  -> FILTERED
    otherwise                      -> NORMAL, recurse
```

This removes the last whole-program step from the hot path — including the classpath-wide
`view.getClasses()` resolution already noted as a deferred cost for `buildcg` (it resolves the JDK
and all dependency jars before `--prefix` filtering). Injected as a collaborator; instance methods,
no statics.

**2. `CYCLE` is not used. Global `visited` set instead of `pathAncestors`.**

This is deliberate and must not be "fixed" later. Three facts:

- **`CYCLE` was never a termination guard.** `discoverDFS` terminates on
  `if (visited.contains(sig)) return;` as its first statement. `classifyCallee`'s `pathAncestors`
  check runs afterwards and merely skips a recursive call that `visited` would have short-circuited
  anyway.
- **Today's `cfg-index` never emits it.** Across 15,165 methods / 52,726 children in the jdtcore
  index, `cycle: true` appears zero times; the only child flags ever produced are `ref` and
  `filtered`. The call graph nonetheless contains 331 back-edges and 173 directly self-recursive
  methods — all emitted as plain `ref: true`. A flat `refIndex` has no tree expansion to guard, so
  a back-edge needs no special marking. (`CYCLE` existed because `xtrace` produced an expandable
  *tree*, where a back-edge child would otherwise expand forever.)
- **Emitting it would break equivalence.** `cycle` is still *consumed* — `xtrace_slice.py:104`,
  `calltree_print.py`, `xtrace_semantic.py:169`, `frames_print.py`,
  `xtrace_src_flat_paths_assemble.py` all treat a `cycle` node as a leaf and skip it. That code is
  dead today because nothing produces the field. If rooted mode emitted `cycle: true` on
  back-edges, those consumers would begin pruning at recursion points and a rooted slice would
  silently differ from a whole-program slice — violating the correctness gate below.

The invariant that does matter is preserved by `visited`: **every child with `ref: true` is a key
in `refIndex`.**

**3. Iterative DFS, not recursive.**

The deleted `discoverDFS` recursed. With deep legacy call chains this risks `StackOverflowError`
(`scripts/bytecode.sh` already sets `-Xss4m`). Use an explicit stack. Same result, no depth
ceiling, no cost.

### Callee provider

`buildCalleeProvider()` is reused as-is, so both existing behaviours are preserved unchanged:

- **with `--call-graph`** — callees come from the prebuilt graph (CHA-resolved virtual dispatch)
- **without** — callees are computed on demand from bytecode (declared invoke targets only)

This semantic difference already exists in `cfg-index` today; rooted mode inherits it rather than
introducing it. Without a call graph, the DFS builds the body of each *reachable* method to find
its callees — still proportional to the reachable set.

### Root resolution

`MethodResolver.resolveByName(class, method)` and `resolveByLine(class, line)` already exist and
**already implement the required behaviour**:

- class not found -> throws `Class not found: <fqcn>`
- method not found -> throws `No method named '<name>' in <fqcn>`
- **method name overloaded -> throws**, listing every candidate's signature and its start line, and
  telling the user to `Use --from-line to disambiguate.` It does *not* silently pick the first
  overload.
- a callee that does not resolve -> **not an error**; it is a `FILTERED` leaf, exactly as today

So root resolution needs **no new logic** — only a public accessor, since
`BytecodeTracer.resolveMethodByName` is currently package-private.

(Two related silent-first-match bugs exist nearby and are **out of scope**: `resolveBySignature`
uses `.findFirst()`, and `cfg-root`'s `find_root_sig` uses `next(...)`. Neither is on this path.)

## Note: what comes after `cfg-root` is optional

Rooted mode changes nothing downstream, but it is worth recording where the pipeline can stop,
because the schemas invite a wrong assumption.

`cfg-root` and `xtrace-slice` emit the **same** `{trace, refIndex}` envelope. `xtrace-slice` is a
transform, not a schema change, and it does two separable jobs: `--expand-refs` (inline `ref`
bodies) and slicing (`--from` / `--to`).

`--expand-refs` **adds no information**. Every body it inlines is already in `cfg-root`'s
`refIndex`, keyed by signature; expansion is a denormalisation that joins the flat map into the
tree so a consumer need not follow pointers. It also duplicates: a method called from twenty sites
is inlined twenty times, and cyclic expansion has to be actively avoided.

```
cfg-root envelope (refs NOT expanded):        after --expand-refs:
  handleGet        blocks=2                     handleGet        blocks=2
    processOrder   ref=true  blocks=0             processOrder   blocks=6
                   ^ stub; body is in refIndex      findById     blocks=0
                                                    transform    blocks=2
```

So whether `xtrace-slice` is required depends solely on the consumer:

- **Consumers that walk `trace` expecting inline bodies need `--expand-refs`.** Verified:
  `xtrace-semantic` runs on a raw `cfg-root` envelope but yields a degenerate graph, because a
  `ref` stub has `blocks: []` and there is nothing to render. It walks the tree; it does not
  resolve refs.
- **Consumers that resolve `ref: true` against `refIndex` themselves do not.** `cfg-ui` already
  works this way — hyperlink navigation, one method per page, no expansion.

Two traps: slicing (`--from` / `--to`) *does* discard information and is not obtainable from the
envelope for free; and `--expand-refs` used alone does not populate `sliceParams`, which
`xtrace-src-flat-paths` requires.

For the rooted use case, `cfg-index --from ... | cfg-root` already yields the complete reachable
structure. Anything after that is a choice, not an obligation.

## Testing

The correctness gate is one equivalence property:

> **Rooted output equals the reachable subset of whole-program output, exactly.**

```
cfg-index --cfg-output all.json                            # whole program
cfg-index --from X --from-method m --cfg-output one.json   # rooted
assert one.json.refIndex == reachable(X, all.json.refIndex)
```

This pins the whole feature. If the lazy classifier disagrees with `knownSignatures` on a single
callee, or the DFS drops or adds a method, or a back-edge is classified differently, it fails.

Supporting tests:

- **Classifier unit tests** — one per branch: outside `--prefix`, unresolvable, no body, in-project
  with body. Each must produce the documented classification.
- **DFS unit tests** — self-recursive method terminates and appears once; mutual recursion (A->B->A)
  terminates with both as `ref: true` keys; a filtered callee is a leaf and is not followed; a
  method reachable by two paths appears once.
- **Ambiguity test** — an overloaded root fails and names every candidate.
- **E2E** — rooted -> `cfg-root` produces the same envelope as whole-program -> `cfg-root`, on the
  existing fixtures.

## Expected result

Runtime proportional to the reachable set, with no whole-program step remaining. On the jdtcore
figures above: roughly 5x in the absolute worst case, 100-400x for a typical root, plus the
elimination of the classpath-wide `getClasses()` resolution.
