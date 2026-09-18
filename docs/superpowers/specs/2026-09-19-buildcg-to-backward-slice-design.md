# buildcg-to: Backward-Sliced Call Graph — Design

**Date:** 2026-09-19
**Status:** Approved for planning
**Builds on:** `2026-07-14-buildcg-root-seeded-cha-design.md` (which made `buildcg` forward-seedable)

## Problem

`buildcg --from`/`--seeds` makes the forward question cheap: seed CHA from the roots you care about
and pay for the reachable set instead of the whole program.

The backward question — *who reaches this method?* — has no such option. `calltree --to-method`
answers it, but only from a **whole-program** graph (`assert_not_backward_on_seeded`), so the cost
of asking "who calls this one method" is the cost of building everything.

That cost is the target here. Output size is not: a backward slice extracted from a whole-program
graph is already available downstream, and adding a `--to` post-filter to `buildcg` would save
nothing.

## Why a backward build can be cheaper

CHA is forward by construction. `ClassHierarchyAnalysisAlgorithm.initialize(entryPoints)` explores
outward, and there is no backward seed: knowing who calls `X` requires resolved call sites in every
candidate caller.

But the *expensive* part of CHA is not the body conversion — it is
`view.getTypeHierarchy().subtypesOf(declaredType)`, called once per call site. That is what
`CachingTypeHierarchy` exists to memoize (43× on a large codebase), and it is why
`--dispatch-scope project` exists at all: the big subtype sets are library-rooted, and
`java.io.Serializable` resolves to five figures.

Inverting the resolution rule removes exactly that cost. Reading
`ClassHierarchyAnalysisAlgorithm.resolveCall`, a call site with invoke-expression signature
`D::ss` resolves to a target `C::ss` in these cases, and only these:

| forward case in `resolveCall` | inverse, given target `C::ss` |
|---|---|
| static / `JSpecialInvokeExpr` / unresolvable target | call site keyed `(C, ss)` |
| `targetMethod` non-abstract, added directly | `D` such that lookup from `D` upward first hits `C` |
| `resolveAllCallTargets`: `C ∈ subtypesOf(D)` | `D ∈ supertypesOf(C)` |
| default method via `clazz.getInterfaces()` | `C` an interface with a default `ss`, reached through an implementor |
| `JInterfaceInvokeExpr` + `noImplementedMethod` | a subtype of `C` declaring no `ss`, dispatch walking up to `C` |
| `JDynamicInvokeExpr` | **no callers** — CHA returns `Stream.empty()`, so the backward walk must find none either |

Every hierarchy query in that right-hand column is rooted at **the target's own class** —
`supertypesOf(C)`, `subtypesOf(C)` — never at an arbitrary library type named by a call site. The
unbounded query is gone.

What remains, and cannot be avoided, is one pass over every project body to find the call sites at
all. That is the floor cost of `buildcg-to`. **It is not yet measured.** If it turns out to be most
of whole-program's wall time, the win is small, and that number is the finding — see Verification.

## Command: a separate subcommand, a shared artifact

`buildcg-to` is its own picocli subcommand, not a flag on `buildcg`.

**Split the command.** The two share no option surface beyond `--output` and the
classpath/`--prefix` mixin. `--to` is mutually exclusive with `--from`, `--from-method`,
`--from-line` *and* `--seeds` — three seeding modes on one command, with validation growing
combinatorially and a `--help` explaining two unrelated cost models. `--dispatch-scope` is
forward-blowup medicine and means something different backward.

**Share the artifact.** The output is a `CallGraphResult` written by `CallGraphJsonWriter`, with the
same schema, the same bridge collapse, and the same consumers. Splitting the command must not split
the schema.

Note for naming and docs: the output is **not a reverse call graph**. Edges remain
`caller → callee`. What is reversed is the *search*; the artifact is a forward-edged call graph
restricted to a backward slice.

### Options

```
bytecode --prefix <pkg.> <classpath> buildcg-to --to <spec> [--to-seeds <file>] [--output <file>]
```

`--to` takes the same grammar as `--seeds`: a full method signature `<C: R m(A)>`, or a class FQCN
standing for every non-abstract, body-bearing method that class declares. `--to-seeds` takes many
such specs from a file, one per line, `#` comments and blanks ignored — the backward mirror of
`--seeds`, with the same "a spec matching nothing is a warning, an entirely empty resolution is an
error" rule.

**No depth bound.** The walk runs to the roots. A target that is a hot utility method will reach
most of the program, and then `buildcg-to` costs roughly what whole-program costs, with extra
machinery — that is the honest outcome, not a bug to paper over with a knob that would return a
truncated graph no consumer could distinguish from a complete one. Per-level frontier sizes are
logged so a blow-up is visible while it happens.

## Algorithm

New `BackwardCallGraphBuilder` in `bytecode-analysis`, sibling of `CallGraphBuilder`, reusing
`CallSiteRef`, `MethodLineRange`, `CallGraphResult`, `scanBodyExtras` and the bridge collapse.

**Phase A — call-site index.** One parallel pass over `tracer.getProjectClasses()`, every body, via
`stmtAnalyzer.extractInvoke(stmt)`, producing

```
(declaredClassType, subSignature) → [(callerSig, stmtId, line, invokeKind)]
```

No hierarchy query appears in this phase. It replaces CHA's single-threaded worklist with a
parallel scan, and it is the floor cost.

**Phase B — backward fixpoint.** A worklist seeded with the resolved `--to` targets. For each
target `C::ss`, the index keys that can reach it are exactly the inverse table above. Each hit
yields a caller and the call site it was found at; unvisited callers join the worklist. A visited
set of signatures terminates the walk, including through recursive cycles.

Bridge methods need no special handling here. A bridge is simply another caller discovered by the
walk, and the existing collapse rewrites `caller → bridge → real` afterwards — provided the bridge
is in the ancestor set, which it is by construction. `scanBodyExtras` already detects bridges
whole-program (a modifier flag, not a body), so the collapse sees every bridge regardless of scope.

**Phase C — assembly.** Path edges only. `methodLines` scoped to the ancestor set through
`scanBodyExtras`'s existing scope parameter, exactly as forward seeding already does.

## Schema

New optional top-level `seededTo`, holding the **resolved** target signatures (not the specs),
mutually exclusive with `seededFrom`:

```json
{
  "seededTo": ["<com.example.Svc: void go()>"],
  "callees": {...}, "callsites": {...}, "methodLines": {...}
}
```

Three states, distinguished by which field is present:

| fields | meaning | edges present |
|---|---|---|
| neither | whole-program | all |
| `seededFrom` | forward slice from those roots | all, within the reachable set |
| `seededTo` | backward slice to those targets | **path edges only** |

### The completeness property

**Every backward query rooted at any method present in a `buildcg-to` graph is complete.** If `M` is
in the slice then `M` reaches a target; every caller of `M` therefore also reaches that target and
is also in the slice, and the edge `caller → M` is a path edge.

This is what makes the consumer rule simple: the guard is not "the requested sig must appear in
`seededTo`", it is "the requested sig must appear in `callees` at all".

### Consumer contract

- **Backward queries** (`calltree --to-method` / `--to-class`): allowed, gated on presence in
  `callees`. `assert_not_backward_on_seeded` learns the `seededTo` case rather than refusing it.
- **Forward queries** (`calltree --from`, `cfg-root --call-graph`, `jspmap`, `cfg-ui`): refused on a
  `seededTo` graph, in the shape of today's `assert_root_reachable` error.
- **Rendering a method's children:** a caller's `callsites` holds only its *path* call sites. Any
  consumer that shows siblings must say "backward slice — non-path calls omitted" rather than
  present the method as fully expanded. This is the marker earning its keep: a partial method that
  cannot announce itself is how a plausible wrong answer ships.

Touches `CallGraphResult` and `CallGraphJsonWriter` (Java), `calltree.py`, `jspmap.py`,
`ui/cfg_lookup.py` (Python), and the `docs/tools/*.md` pages. The writer and the readers land as
**one commit** — a cross-language schema change cannot be split.

## Verification

The design rests entirely on Phase B's inverse being exhaustive. A missed case does not throw; it
silently returns fewer callers. The gate is therefore the deliverable, not an afterthought.

### Equivalence gate

Build the fixture whole-program with `buildcg`, reverse-BFS the ancestors of `T` from that output,
and compare against `buildcg-to --to T` on **every field**:

- the caller set (missing *and* extra),
- the path edge set,
- every `CallSiteRef` — `stmtId` **and** `line`, not merely presence,
- `methodLines` over the slice.

The expected side comes from SootUp's own CHA output, never from `BackwardCallGraphBuilder`. A gate
keyed on the assumption it is checking confirms anything.

### Prove the gate can fail

Before any green run is trusted: drop one edge, corrupt one `line`, and delete one caller from the
backward result, and confirm each mutation reports non-zero. The gate prints its population beside
its verdict —

```
0 mismatched / 412 callers, 1,038 edges, 1,455 call-site refs compared
```

— because a bare `0` is a claim, not a result.

### Fixture

Built to *catch* the inverse cases, not to agree with them. A fixture agrees with whatever shape was
written into it, so it must contain, deliberately, one instance each of:

- a default method on an interface,
- a generic override producing a bridge,
- a diamond of interfaces,
- an abstract class in the middle declaring no implementation,
- a subtype inheriting its implementation from above,
- a `private`/`super` (`JSpecialInvokeExpr`) call,
- a static call,
- a lambda (`JDynamicInvokeExpr`) — CHA finds no target, so the test asserts the enclosing method is
  **absent** from the slice,
- a recursive cycle, for termination.

### Tests

Written failing first, one per inverse row in the table above, plus:

- a target with no callers at all — an empty slice is a valid answer, reported on stderr, not an
  exception,
- multiple `--to` targets with overlapping slices,
- byte-identical output across runs, as `buildcg` already guarantees (d352963),
- E2E in `test-fixtures/`, mirroring `test_buildcg_rooted.sh`: the real CLI on the real fixture,
  diffed against the whole-program-derived expectation.

### Performance

Per-phase wall time is logged. The spec is amended with measured `buildcg-to` vs whole-program
numbers on the same input once both run. If Phase A dominates, that is the finding and it is
recorded here as such — including the case where it says this was not worth building.

## Out of scope

- Output size. A backward slice of a whole-program graph is already obtainable via
  `calltree --to-method`; this design exists for build time alone.
- Any depth bound on the backward walk.
- Changing `buildcg`'s own options or behaviour.
