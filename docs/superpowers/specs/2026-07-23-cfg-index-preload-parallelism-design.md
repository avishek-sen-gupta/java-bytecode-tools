# cfg-index: Parallel Body Pre-Load and Text-Free Source Lines — Design

**Date:** 2026-07-23
**Status:** Approved for planning

## Problem

`cfg-index` is slow, and the visible symptom points at the wrong place. `CachingTypeHierarchy`
progress lines appear during a `cfg-index` run even though `buildcg` has already been paid for,
which reads as "the call graph is being rebuilt".

It is not. Measured on the repo's own `java/bytecode-cli/target/dependency/*.jar` — 13,294 classes,
95,906 methods with bodies, no `--prefix` — with JFR (15,967 execution samples over a 178 s run):

| Phase | Wall | % CPU samples |
|---|---|---|
| Class enumeration | ~10 s | small |
| **`SootMethod.getBody()` pre-load (serial)** | **113 s** | **50.7 %** |
| → of which `TypeAssigner` / `TypeResolver` | | 35.4 % (`Body$BodyBuilder.replaceLocal` alone: 31.0 %) |
| CFG build + JSON stream (10 threads) | 45 s | 31.8 % |
| → `stmt.toString()` inside `toStmtDetail` | | 6.5 % |
| → Jackson serialization | | 12.0 % |
| `subtypesOf` | | **0.5 %** |

Two conclusions:

1. **`CachingTypeHierarchy` is a red herring.** It is called — 150,000+ times, at a 97–99 % hit
   rate — but from SootUp's `TypeAssigner` body interceptor during Jimple body construction, not
   from call resolution. `cfg-index` never resolves calls; it reads them from `callgraph.json`.
   The cost is 0.5 % of CPU. It looks guilty only because its log lines are hardcoded with a
   `[buildcg]` prefix (`CachingTypeHierarchy.java:161,177,213`), and because nobody expected body
   construction to consult the hierarchy at all.
2. **The dominant cost is one single-threaded phase.** The serial body pre-load at
   `ForwardTracer.java:218` is 63 % of wall-clock while nine cores idle.

## The measurement that unblocks this

The comment at `ForwardTracer.java:209-215` explicitly forbids parallelising the pre-load:

> A parallel pre-load was measured faster (17.0s -> 12.1s on a 15,165-method corpus) but produced
> output differing from the serial baseline in 10,679 of those methods. [...] whether the serial
> path is even deterministic run-to-run was never established.

That last sentence is the flaw in the original experiment, and it has now been established. Running
the pre-load **serially twice**, in independent `JavaView`s, and fingerprinting every method two
ways — structurally (block count, and per statement its ordinal, line, invoke signature, and branch
condition) and textually (`Stmt.toString()`):

```
serial-1 vs serial-2 : blockCountDiff=0  structuralDiff=0  textOnlyDiff=5776  (of 95,906)
serial-1 vs parallel : blockCountDiff=0  structuralDiff=0  textOnlyDiff=5796  (of 95,906)
```

Serial-versus-serial already diverges in ~6 % of methods. Parallel diverges by the same amount, in
the same way: **zero structural difference**, only Jimple local *names*, which vary across
independently-built views. The original 10,679-method observation was measuring pre-existing
nondeterminism and attributing it to parallelism.

`CfgDeterminismTest` already documents this exact property — local names vary, `cfg-index` never
emits them — and deliberately excludes `toString()` from its comparison. The unstable text is
outside `cfg-index`'s output surface: blocks carry only `stmtId` + `line`, and `sourceTrace` carries
line / calls / branch. Branch condition strings were included in the *structural* fingerprint and
were stable.

Measured effect: pre-load 108 s → 45 s (2.4×). The ceiling is 2.4× rather than 10× because
`JavaView.getClass` is `synchronized`, so class resolution during body building serialises.

## Design

Two independently-committable units. Unit 1 first: smaller blast radius, and it lets Unit 2 be
re-measured against a CFG phase that is already doing less work, so the attribution stays clean.

### Unit 1 — text-free source lines

`StmtAnalyzer.toStmtDetail` computes `stmt.toString()` for every statement into `StmtDetail.text`.
`cfg-index` never reads it: `FrameBuilder.buildFrame` is called from exactly one place —
`ForwardTracer.buildMethodCFG` — which uses `frame.sourceTrace()` and ignores `frame.stmtDetails()`.
6.5 % of total CPU is spent building strings that are discarded.

`StmtAnalyzer` gains `toSourceLines(List<Stmt>)`: the same fold that `buildStmtDetails` +
`deduplicateToSourceLines` performs, computing line / callTarget / branch straight from each `Stmt`,
never calling `toString()` except for the branch condition (which is emitted, and which the
measurement showed to be stable). `FrameBuilder.buildFrame` calls it and returns `List.of()` for
`stmtDetails`.

`buildStmtDetails` and `deduplicateToSourceLines` are untouched — `IntraproceduralSlicer` (the
`trace` command) does emit `StmtDetail.text`, and is the only production consumer of it.

The invariant is directly testable:

    toSourceLines(stmts) == deduplicateToSourceLines(buildStmtDetails(stmts))

for every method in the fixture corpus. This is the test, and it can fail — a divergence in
callTarget derivation or branch handling breaks it.

### Unit 2 — parallel body pre-load

`sigToMethod.values().parallelStream().forEach(SootMethod::getBody)` at `ForwardTracer.java:218`.

The comment above it is replaced. It should not be deleted: the warning has value, only its
conclusion was wrong. The replacement records what was measured — 0 structural diffs, ~6 % text-only
local-name noise present in serial-versus-serial too, and why that noise is outside the output
surface — so that a future reader does not re-run the same flawed experiment.

## Verification

The gate is **cfg-index output is unchanged**, compared order-insensitively: parsed JSON, `refIndex`
key order ignored.

Key order is deliberately not pinned. It already wanders between runs (two identical runs on the
95,906-method corpus produced files of identical size differing at byte 48), and no consumer depends
on it — every consumer indexes `refIndex` by signature. `CfgDeterminismTest` sorts methods before
comparing, so it normalises this away and cannot see it. Making the output byte-reproducible is a
real and separate improvement, but it is not this change, and folding it in would mean the gate is
also testing an ordering change.

**The gate must be proven able to fail before it is trusted.** Per the project's verification rules,
run the comparison first against deliberately corrupted output — drop one block from one method,
shift one line number — and confirm it reports non-zero. A clean run means nothing until that has
been observed. Every count is reported with its denominator: `0 differing / 95,906 compared`, never
a bare `0`.

Two levels, both required:

- **Fixture** (`test-fixtures/classes`, prefix `com.example.app`) — in the JUnit suite, so it guards
  permanently. But a 372-method fixture contains no lock contention at all; it cannot exercise what
  Unit 2 changes. A fixture agrees with whatever was written into it.
- **Scale** (the 95,906-method corpus above) — a one-off before/after run for each unit, per the
  rule that every tool must be exercised on real upstream output end-to-end.

Phase timings are re-recorded after each unit rather than asserting the projected numbers. Expected:
~178 s → ~105 s, output equal.

## Out of scope

- **Dropping `TypeAssigner`** from the interceptor list. Measured: pre-load 131 s → 28 s (4.6×), but
  **11,207 of 95,906 methods (11.7 %) change structurally** — block counts and statement ordinals
  shift, because `TypeAssigner` inserts casts. That invalidates every existing `callgraph.json`
  (`stmtId` is the ordinal in `getBlocksSorted`), so `buildcg` and `cfg-index` would have to move
  together. A separate decision about whether cast-inserted CFGs are wanted, not a performance
  tweak.
- **Pinning `refIndex` key order.** Cosmetic; see above.
- **The `[buildcg]` log prefix in `CachingTypeHierarchy`.** Misleading during a `cfg-index` run —
  it is what made this look like redundant call-graph work — but renaming it changes no behaviour
  and is not required by either unit.
- **`FrameBuilder.buildFlatFrame`**, which appears to have no production caller. Noted, not touched.
