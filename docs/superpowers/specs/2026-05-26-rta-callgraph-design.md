# CHA Call Graph Design

**Date:** 2026-05-26

## Goal

Replace the hand-rolled CHA-style call graph builder in `CallGraphBuilder.java` with SootUp's
`ClassHierarchyAnalysisAlgorithm`, deleting ~245 lines of custom algorithm code while preserving
the existing `CallGraphResult` output contract and keeping all E2E tests green.

## Background

The current `CallGraphBuilder.buildCallGraph()` runs four custom phases:

1. Index method signatures and pre-warm body cache (parallel)
2. Build interface→implementations and superclass→subclass maps (concurrent)
3. Scan every method body for invoke stmts and resolve targets via Phase 2 maps (parallel)
4. Collapse bridge methods

This is effectively Class Hierarchy Analysis (CHA): for every virtual/interface call, all known
implementors are included as targets regardless of whether they are ever instantiated. SootUp
ships `ClassHierarchyAnalysisAlgorithm` which implements this same semantics — and is well-tested.

RTA was considered but rejected: RTA only resolves virtual dispatch to classes instantiated via
`new` expressions in reachable code. J2EE codebases heavily use dependency injection (Spring IoC,
CDI, JNDI) where business objects are rarely created with `new` directly. RTA would produce a
severely under-approximate call graph for these codebases. CHA is the correct choice.

## Output contract (unchanged)

`CallGraphResult` stays identical:

```
callees      Map<String, List<String>>          caller sig → callee sigs
callsites    Map<String, Map<String, Integer>>  caller → callee → call-site line
methodLines  Map<String, MethodLineRange>       sig → (lineStart, lineEnd)
```

Written to JSON as `{ "callees": {...}, "callsites": {...}, "methodLines": {...} }`.

`ForwardTracer` reads only `callees`. The Python `db_index` pipeline reads all three fields.
Neither changes.

## Architecture

`buildCallGraph()` is restructured into two sequential steps:

### Step 1 — CHA graph

```
entry points = all SootMethods where hasBody() && !isAbstract()
cg           = new ClassHierarchyAnalysisAlgorithm(view).initialize(entryPoints)
callees      = for each method in cg: sig → [callee sigs that are project methods]
```

Entry points are all body-having non-abstract project methods. This preserves whole-program
coverage matching the current behaviour — every method is reachable by definition.

Callee filtering: only edges where the callee signature resolves to a project method are kept
(same semantics as today — JDK/library callees are excluded).

### Step 2 — Body scan for callsites and methodLines

A single parallel pass over all project method bodies extracts:

- `callsites`: for each invoke stmt, record `(callerSig, calleeSig, stmtLine)` — no dispatch
  resolution needed, these are raw invoke targets (same precision as today for line attribution)
- `methodLines`: min/max source line across all stmts in the body

This is much simpler than Phase 1+3 of the old code because dispatch resolution is now CHA's job.

### Step 3 — Bridge collapse (unchanged)

`collapseBridgeMethods()` and `collapseCallsiteBridges()` run on the outputs of Steps 1 and 2,
exactly as before. Bridge detection (ACC_BRIDGE flag) still comes from body inspection in Step 2.

## Files changed

| File | Change |
|------|--------|
| `java/bytecode-analysis/src/main/java/tools/bytecode/CallGraphBuilder.java` | Replace `buildCallGraph()` body; delete `buildMethodIndex()`, `buildIfaceMap()`, `collectTransitiveSuperInterfaces()`, `resolveWithInheritance()`; add `buildChaGraph()`, `scanBodyExtras()` |
| `java/bytecode-analysis/pom.xml` | Add explicit `sootup.callgraph` dependency (currently transitive via `sootup.qilin`; made explicit so the intent is clear and the dep survives future refactoring) |

No other files change. `CallGraphResult`, `MethodLineRange`, `BuildCgCommand`, `ForwardTracer`,
and all Python consumers are untouched. No fixture classes need modification.

## Tests

The acceptance criterion is that all E2E tests pass after the change:

- `test-fixtures/tests/test_buildcg.sh`
- `test-fixtures/tests/test_full_pipeline.sh`
- Any other E2E tests that invoke `buildcg` as a step

Existing `CallGraphBuilderTest` integration tests (edges exist between fixture classes,
`methodLines` populated with valid ranges, `callsites` populated) also serve as regression
coverage and must continue to pass.

Phase-specific unit tests that test internal implementation details of the deleted phases
(`CollapseBridgeMethodsTest`, `MethodLinesCollectionTest`) are kept — the methods they test
(`collapseBridgeMethods`, `collapseCallsiteBridges`, `MethodLineRange`) are unchanged.

No new unit tests are added for `buildChaGraph()` or `scanBodyExtras()` — the integration and
E2E tests provide sufficient coverage.

## Known caveats

- SootUp's CHA logs `WARN` for unresolved JDK types (e.g. `java.lang.Object.<init>`). These are
  expected and harmless — we only use project-side edges.
- CHA output should be equivalent to the current hand-rolled builder: both include all known
  subtypes as virtual dispatch targets regardless of instantiation.
- The `callsites` body scan uses raw invoke targets (no polymorphic expansion). This matches
  today's behaviour — `callsites` records where a call physically appears, not all possible
  runtime targets.
