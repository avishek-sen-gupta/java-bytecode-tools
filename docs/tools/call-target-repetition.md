# call-target-repetition — Call-Target Repetition Diagnostic

Diagnostic tool (not part of the main analysis pipeline): measures how much virtual/interface
call sites in a codebase collapse onto the same target method signature. Answers one question —
*how many call sites, on average, share each distinct target method signature?* — to help decide
whether a codebase would benefit from caching that's keyed by target method signature, as opposed
to caching that's keyed by type (which [`buildcg`](buildcg.md) already does via
`CachingTypeHierarchy`).

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> call-target-repetition`

## Options

None beyond the shared `--prefix`/`<classpath>` arguments — no `--output` flag; it always prints a
plain-text report to stdout.

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## What it measures

For every entry-point method's body, it counts virtual (`invokevirtual`) and interface
(`invokeinterface`) call sites and tallies how many target the same method signature. It does
**not** run CHA or build a call graph — it's a cheap, standalone body scan, orders of magnitude
faster than `buildcg` on the same codebase.

## Output

Plain text to stdout:

```
Total virtual/interface call sites: 35
Distinct target method signatures:  19
Repetition ratio (call sites / distinct targets): 1.84x

Top 19 most-repeated call targets:
      12  <java.io.PrintStream: void println(java.lang.String)>
       3  <com.example.app.RecursionService: void recurse(int)>
       3  <com.example.app.OrderRepository: java.lang.String findById(int)>
       2  <com.example.app.ExceptionService: void handleException(int)>
       1  <com.example.app.OrderService: java.lang.String transform(java.lang.String)>
       ...
```

The top-20 list is sorted by call-site count, descending.

## Examples

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes call-target-repetition
```

## Notes

- Origin: built while investigating why `buildcg` stayed slow on a large codebase even after
  `CachingTypeHierarchy`'s `subtypesOf` memoization — the type-level cache doesn't help SootUp
  CHA's `resolveAllCallTargets`, which re-does its own uncached per-candidate work on *every* call
  site, even when the candidate list came from cache. A high repetition ratio (many call sites
  sharing few distinct targets) is the signal that would justify adding a second cache keyed by
  target `MethodSignature` on top of the existing type-level one — see
  `docs/tools/buildcg.md`'s "Per-type diagnostics" note for the related `subtypesOf`-level
  instrumentation this tool complements.
- No such fix has been implemented yet; this tool exists to gather the evidence needed to decide
  whether it's worth pursuing.
