# Inter-procedural DDG edges: key on the pair, index once

Date: 2026-09-27

Follows `e8f50b5` (*perf: index DDG nodes by method sig in InterProcEdgeBuilder*), which removed
one of four per-call-edge scans. Raised by the review of that commit.

## Problem

Two facts with one cause.

**`InterProcEdgeBuilder` emits 47% duplicate edges.** Since
`2026-07-13-calltree-call-site-edges-design.md`, `calls` carries **one edge per invoke
statement**. `InterProcEdgeBuilder` keys only on `(fromSig, to)`. So for a pair with *k* call
sites, `calls` holds *k* entries, and each entry loops over **all *k*** matching call-site nodes
in the caller. Work is Σk²; every edge is emitted *k* times.

**It is also the whole remaining runtime.** Measured on this repo's own `ddg-inter-cfg` output
(127 methods) replicated ×37 — 4,699 methods / 73,186 nodes / 81,363 LOCAL edges / 18,981 calls,
matching the 4,735 / 19,595 of `e8f50b5`'s report:

| | HEAD | this design |
|---|---|---|
| time | **47.2 s** | **0.06 s** |
| edges emitted | 64,343 | 34,262 |
| distinct edges | 34,262 | 34,262 |
| duplicates | **30,081 (47%)** | 0 |

The distinct edge sets are identical: 0 in HEAD only, 0 in the candidate only, out of 34,262
checked each way. That gate was proven able to fail — removing one `ASSIGN_INVOKE` guard from the
candidate made it report 481 spurious edges.

Duplication is real, not an artefact of the replication: the un-replicated 127-method run is
20.6% duplicate edges overall — 813 of 3,938 — and **47% of its inter-procedural edges**
(813 of 1,739 PARAM / CONST_PARAM / RETURN). Worst single edge: 12 copies.

**No consumer absorbs them.** `DdgSliceBuilder:51` and `prolog_extract.py:1052` both append
unconditionally. A real backward slice over this artifact carries 7 duplicate edges out of 172.

## What `e8f50b5` fixed, and what it did not

`nodesByMethod` removed the O(|nodes|) scan. The *recomputation* stayed: sampling HEAD (7,817
samples in `org.mojo` frames) shows every hot line is work that depends only on a method, redone
once per call edge and again per duplicate call site.

| share | line | redone per call edge |
|---|---|---|
| 30% | `findReachingDefId:139` | scans all 81,363 LOCAL edges, per argument |
| 19% | `buildParamEdges:184` | `PARAM_IDENTITY` regex over the callee's nodes |
| 19% | `buildParamEdges:195` | `matchesSubSignature` over the caller's nodes |
| 32% | `buildReturnEdges:60,71` | both filters again, for the same pair |

**No single further index helps.** Disabling each of the three indexes below one at a time costs
only 1.8 s, 2.2 s and 2.2 s; hoisting all of them together is what reaches 0.06 s. The shape of
the defect is *per-method work done per call edge*, not a missing lookup.

## Decision: the pair is the identity

This design declares an inter-procedural DDG edge a fact about a `(caller, callee)` pair, and
dedupes `calls` accordingly. That deliberately contradicts, for these two passes only, the thesis
of `2026-07-13-call-site-identity-is-the-statement-design.md`.

It is not a free choice. The statement identity is unavailable:

- `CallTreeEdge` has no `callSiteStmtId` field, so Jackson drops the one `calltree.py:92` writes.
- Adding it would not help, because **`buildcg` and the DDG builder number statements
  differently.** In `OrderService.processOrder`:

  | statement | line | buildcg | DDG |
  |---|---|---|---|
  | `order = ...findById(id)` | 17 | `#s3` | `#s6` |
  | `result = ...transform(order)` | 21 | `#s5` | `#s3` |
  | `...save(result)` | 22 | `#s7` | `#s2` |

  `#s3` already names two different statements. A gate keyed on `stmtId` would report 3/3 matched
  while two of three were wrong.

Converging those two conventions is a breaking cross-language schema change that must land as one
commit. It is out of scope here and recorded below.

## Design

### One indexing pass

A single loop over `nodes` — one `switch` on `kind` — builds an `Index`:

| field | key → value | replaces |
|---|---|---|
| `nodeIndex` | id → node | unchanged |
| `callSitesByCaller` | method → subSignature → nodes | the per-call-edge `matchesSubSignature` filter |
| `paramTargetsByMethod` | method → `ParamTarget`s | the per-call-edge `PARAM_IDENTITY` regex |
| `returnNodesByMethod` | method → RETURN nodes | the per-call-edge RETURN filter |
| `localEdgesByTo` | edge target → LOCAL edges | `findReachingDefId`'s full-list scan |

`extractSubSignature` runs once per invoke node plus once per distinct pair, instead of once per
(call edge × caller node).

### Pairs, and a set for output

`calls` is reduced to a `LinkedHashSet<CallPair>`; both passes iterate pairs. Edges are collected
into a `LinkedHashSet<DdgEdge>`, which gives the invariant the tests can hold: **the pass never
emits the same edge twice.** The set also absorbs the 629 residual duplicates that survive pair
dedup — two distinct call sites whose argument shares one reaching definition genuinely produce
one edge, stated twice.

### Public surface shrinks back

`e8f50b5` added a second public overload of each pass taking the index. Nothing in `main` calls
the `List` forms; nothing in tests calls the `Map` forms. One entry point per pass survives —
the `List` signatures the 34 existing tests already use — and `build()` constructs the `Index`
once for both. `findReachingDefId` takes `Map<String, List<DdgEdge>>` in place of
`List<DdgEdge>`; its four tests build the map.

## What does not change

- Sub-signature matching stays as loose as it is today: it is what makes interface dispatch
  resolve (`test_inter_proc_iface_dispatch.sh`), and tightening it is a separate decision.
- No edge kind, field or reason changes meaning. The distinct output is identical, proven above.
- `findFirst` semantics: `localEdgesByTo` preserves encounter order within each group, so the
  reaching definition chosen is the same one.

## Files touched

| File | Change |
|---|---|
| `InterProcEdgeBuilder.java` | `Index` record + one indexing pass; pairs; set output; `e8f50b5`'s `Map` overloads deleted |
| `InterProcEdgeBuilderTest.java` | duplicate-emission tests, the sub-signature call-count gate, `findReachingDefId` map argument |
| `test_ddg_inter_cfg.sh` | no duplicate edges in the artifact, with the population printed |
| `test_ddg_slice.sh` | no duplicate edges in a slice over a multi-call-site pair |
| `docs/tools/ddg-inter-cfg.md` | the pair is the edge identity; duplicate call sites collapse |

## Testing

- **The finding, and it fails today**: a caller with two invoke statements to one callee. Assert
  exactly one PARAM edge per (reaching definition, parameter node) and exactly one RETURN edge per
  (return node, call site). HEAD emits each twice.
- **A gate that can fail, on the count**: assert `0 duplicates / N emitted` — *printing N* —
  across `BwTwoSites#twice`, whose 18 edges hold 4 duplicates today. Prove it fires by reverting
  the pair dedup before trusting the zero.
- **A gate on the work, not the clock**: a test subclass overrides the public
  `extractSubSignature` and counts calls. Assert it is called O(invoke nodes + distinct pairs),
  not O(Σk²). This is the only deterministic guard against the recomputation creeping back; a
  wall-clock assertion would be flaky and would not say *why* it regressed.
- **Nothing else moved**: the 34 existing tests are the proof. None should need editing beyond
  `findReachingDefId`'s argument type, and one that does is a finding.
- **Real upstream output, end to end**: the e2e assertions run on a genuine
  `buildcg → calltree → ddg-inter-cfg → ddg-slice` pipeline, not a hand-written artifact. No new
  fixture is needed — `test-fixtures/src` already holds five multi-call-site pairs, and three of
  them reproduce the defect today:

  | root | edges | distinct | duplicates |
  |---|---|---|---|
  | `BwTwoSites#twice` | 18 | 14 | 4 (CONST_PARAM) |
  | `CallSiteFixture#sameLineTwice` | 17 | 13 | 4 (PARAM) |
  | `CallSiteFixture#sameLineTwiceAction` | 19 | 15 | 4 (PARAM) |

## Units

1. `Index` + the single indexing pass; both passes read from it; `Map` overloads deleted. The
   sub-signature call-count gate. No behaviour change.
2. Pair dedup and set output. The duplicate-emission tests and the zero-with-population gate.
   **This is where the finding is fixed.**
3. `localEdgesByTo`; `findReachingDefId` takes the map. Its four tests updated.
4. E2E assertions and docs.

## Risks

- **Emission order changes.** Pairs are iterated in first-seen order, not call order, and the
  output is a set. The distinct set is identical, but any consumer depending on list order would
  see a difference. Nothing found that does; a reordering is worth one deliberate check against
  the Prolog round-trip fixture.
- **The set hides a future regression.** Once output is a `LinkedHashSet`, re-introducing Σk²
  looping would cost time but produce no wrong edges — so the duplicate tests would stay green.
  The sub-signature count gate in unit 1 is what actually guards it, which is why it comes first.
- **This forecloses per-call-site edges** until the two `#sN` conventions converge. If that
  convergence ever happens, the dedup in unit 2 is the line to revisit, and this section is the
  pointer to it.

## Not in scope

- **Converging `buildcg`'s and the DDG builder's statement numbering**, and carrying
  `callSiteStmtId` into `CallTreeEdge`. Its own spec; a breaking cross-language schema change.
- **`DdgSliceBuilder.incomingEdges`** rescans all edges per visited node — O(visited × edges), the
  same family. A latent trap, not a live problem: measured 0.64 s over 73,186 nodes and 145,706
  edges, because the slice visited 115 nodes. Its duplicate edges are fixed here, at the source.
- **`FieldDepEnricher`** is O(field reads × nodes): 261,096 `FIELD_WRITE` regex matches to find
  104 candidate pairs at 127 methods, 53 ms. Quadratic in program size, so it projects to roughly
  a minute at 4,700 methods — projected, not measured. It is opt-in behind `--unbounded` and so
  formed no part of the 53 s. Its own spec.
- Tightening sub-signature matching, and the `(String)` cast on a `Map<String, String>` value.
