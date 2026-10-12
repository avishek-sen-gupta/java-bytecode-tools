# Findings: `extra-cp`'s jar-level "fuller definition" ordering can prefer a stale copy

> **Archived investigation.** Status: fixed in `2bea9ec` (referenced JARs outrank implementor-only JARs); extras that define one class differently now warn on stderr — see [extra-cp Known limitations](../tools/extra-cp.md#known-limitations).

**Status:** diagnosed, root cause confirmed via live reproduction against a real corpus;
fix direction **not decided** — this doc exists because the fix requires a design choice
I'm not confident making unilaterally, not because the diagnosis is incomplete.

All identifiers below are genericized; this is not specific to any one project's class
or module names, and the mechanism reproduces with any pair of same-named JARs that
bundle more than one class inconsistently.

## Symptom (as observed downstream)

A static call-graph build (`buildcg`, consuming `extra-cp`'s resolved classpath) produced
a call graph that was missing an edge a human could directly see exists in the source: a
controller method directly instantiates a plain delegate class
(`new SomeDelegate()`, no interface indirection, no reflection) and calls one of its
methods, but that method call does not appear anywhere in the resulting call graph —
not pruned, not flagged, simply absent, as if the method didn't exist.

No error, no warning anywhere in the pipeline. The build reports success. A downstream
consumer (a backward dataflow slice looking for a specific call several hops past this
missing edge) silently reports "not found" instead of failing loudly.

## Root cause

Two unrelated WAR modules each bundle their own independently-built copy of a
same-named shared EJB client JAR (call it `SharedClient.jar`) in their own
`WEB-INF/lib/`. The two copies are genuinely different builds of the same source:

| Copy | Methods on the shared delegate class | Note |
|---|---|---|
| Owning module's own copy | 35 | Current — has every method the owning module's own source actually calls |
| Unrelated module's copy | 8 | Stale — missing 27 methods, including the one the owning module's controller calls |

Both copies end up on the classpath `extra-cp` computes for the owning module's `buildcg`
run: the owning module's own copy is found correctly, by direct reference resolution
(`_provider_jars`, via the global `class_index`, which **does** correctly resolve the
shared class name to the owning module's own copy — confirmed directly, this part works).
The unrelated module's stale copy is pulled in **separately**, via `_implementor_jars`:
the owning module's own (correct) `SharedClient.jar` also bundles an `@Remote`-annotated
EJB interface, and `_implementor_jars` finds *every* JAR anywhere in the corpus that
implements that interface — which includes the unrelated module's own, independently
stale `SharedClient.jar`, because it happens to also bundle a class implementing (or
related to) the same interface.

So both copies legitimately end up in the extras set for different, individually
correct reasons. The bug is in what happens next: **`_order_preferring_fuller_definitions`
decides final classpath order per-JAR, using "which jar's copy of a shared class
implements a strict superset of interfaces" as the signal for "this JAR's copy is the
fuller/more complete one" — but that signal was computed against whichever class name
happens to collide, not against the specific class that actually matters.**

Confirmed directly: the stale (8-method) JAR's copy of some *other* class it also bundles
implements a strict superset of interfaces compared to the owning module's copy of that
*same other class*. That's enough for `_outranks()` to rule the stale JAR's copy "fuller,"
so `_order_preferring_fuller_definitions` sorts the stale JAR **before** the owning
module's own JAR on the final classpath — even though, for the one class that's actually
used downstream (the delegate with 35 vs. 8 methods), the stale JAR's copy is strictly
worse. SootUp (and any JVM-style classloader) resolves a class by first match on the
classpath, so it loads the stale, 8-method delegate class and has no method to resolve
the controller's call to.

**The underlying design issue:** ordering is decided *per JAR*, but the signal that
decides it ("fuller for class X") is only ever locally true for one specific colliding
class at a time. A JAR that is the better source for class X and the worse source for
class Y (both of which it happens to bundle, both of which collide with a different JAR)
cannot be correctly ordered by any single global per-JAR verdict — "which JAR goes
first" is not actually a well-defined question once two JARs disagree about which one is
fuller depending on *which* colliding class you ask about. This case has exactly that
shape: the stale JAR genuinely does implement more interfaces for one bundled class, and
genuinely has fewer methods for a different bundled class that happens to be the one that
matters.

## Reproduction (methodology, generalizable)

1. Scan the full corpus's `WEB-INF/lib` tree plus the reactor JARs (`scan_jars`,
   `build_class_index`, `build_remote_index`, `project_prefixes` — same calls `main()`
   makes).
2. Call `extra_cp_for(own_jar, ...)` directly for the one reactor JAR whose downstream
   call graph was missing the edge.
3. Confirm `class_index[<the shared class's fully-qualified name>]` already resolves to
   the owning module's own copy — it does; direct-reference resolution is correct.
4. Confirm both colliding JARs are present in the returned extras tuple, and check their
   relative order — the stale one sorts first.
5. Confirm the mechanism: call `_outranks(scan-derived interfaces of stale JAR, ...of
   owning JAR)` directly — returns `True`, because of a *different*, unrelated class both
   JARs happen to bundle, not the class that actually matters.
6. Instrumented the real `closure()` loop (copied inline with print statements, since the
   production function doesn't expose per-round provenance) to confirm which discovery
   mechanism (`_provider_jars` vs. `_implementor_jars`) added each JAR, and in which
   round — confirms the stale JAR arrives one round later than the owning module's own
   copy, strictly via `_implementor_jars`, never via direct reference resolution.

All of the above is deterministic and fully reproducible against the same corpus
snapshot — rerunning the exact same scan+resolve, with no code changes, reproduces the
same (wrong) final order every time. This is not a race or a stale-cache artifact; it's
the documented behavior of the current ordering algorithm operating correctly on an
input shape it wasn't designed to disambiguate.

## Why this is worse than it looks

- **Silent.** No warning, no error, no degraded-mode marker on the output. The call
  graph file is well-formed and large; it just has a hole exactly where this collision
  happens to land.
- **Not sampling-related, not a budget/depth limit.** The missing edge is one hop deep
  from a method that otherwise has every other callee correctly resolved — this isn't a
  "the analysis gave up early" shape, it's "the analysis loaded the wrong class and
  correctly reported that class's (wrong) contents."
- **Scope beyond the one instance checked.** This is a *mechanism*, not a one-off data
  error: anywhere two independently-built, same-named JARs collide, with the "wrong"
  one happening to outrank the "right" one on some unrelated bundled class, the same
  silent edge-loss can occur. I did not check how many other collisions in the current
  corpus hit this shape — only confirmed the one instance a downstream symptom surfaced.

## Candidate directions — not decided, needs a design call

1. **Resolve ordering per class name, not per JAR.** Instead of asking "which JAR goes
   first overall," ask "for *this* class name, which JAR's copy wins," and let different
   colliding class names be satisfied by different JARs in the final classpath if
   necessary (e.g., by physically stripping the losing JAR's copy of that one class name
   from what gets handed to the downstream tool, rather than only reordering whole JARs).
   Correct in principle; bigger surgery — the downstream consumer (`buildcg`) takes a
   flat classpath string, not a per-class resolution table, so this would need either a
   synthesized JAR/overlay per build or a different handoff shape entirely.
2. **Prefer provenance over interface-superset.** A JAR discovered via direct reference
   resolution (`_provider_jars`, backed by the already-correct global `class_index`) is a
   *stronger* signal than one discovered via `_implementor_jars` (a broader "implements
   this interface somewhere in the corpus" sweep). Tracking which mechanism found each
   JAR and preferring provider-sourced JARs over implementor-sourced ones *for the
   specific classes they collide on* would fix this instance, but needs threading
   provenance through the closure, which the current data flow (`frozenset[Path]`, no
   metadata) doesn't carry.
3. **Something else.** I don't have strong conviction between (1) and (2), or whether
   there's a simpler framing I'm missing — e.g., whether "same JAR name, different
   module" collisions should be treated as a distinct, higher-priority case entirely
   (excluded rather than ordered), separate from the genuine "byte-identical copy in two
   places" and "two unrelated classes that happen to collide" cases the existing tests
   already cover.

Whichever direction is chosen, the existing test suite's documented contracts
(`test_extra_cp_for_falls_back_to_alphabetical_when_interfaces_identical`/
`..._incomparable`) depend on `extra_cp_for`'s ordering behaving identically regardless
of the order JARs are handed to `scan_jars` in — any fix that reads `class_index` as a
tiebreaker needs to preserve that scan-order-independence, which the obvious first draft
of such a fix (checking `class_index` directly) does not: `class_index` reflects
`scan_jars`' input order, and `main()`'s production call happens to pre-sort that input,
but `extra_cp_for` itself makes no such guarantee and the existing tests deliberately
pass jars in non-alphabetical order to check the fallback is scan-order-independent.
That's the specific trap I ran into prototyping direction (2) and the reason this is
written up rather than shipped.
