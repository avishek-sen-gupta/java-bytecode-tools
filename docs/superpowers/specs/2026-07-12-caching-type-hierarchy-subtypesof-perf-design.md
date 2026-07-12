# CachingTypeHierarchy.subtypesOf performance fix — design

## Context

`buildcg` uses `CachingTypeHierarchy` (a `TypeHierarchy` decorator) to memoize `subtypesOf`
results per `ClassType`, since SootUp's CHA algorithm calls `subtypesOf` once per virtual/interface
call site and an interface with many call sites otherwise pays the resolution cost repeatedly.

On a real run (53,313 classes, up from a prior ~48,313-class scope — only a ~10% increase), cache
hit rate stayed ~99% throughout, yet total elapsed time exploded non-linearly: a window of ~89
cache misses took 283s (~3.2s/miss average), compared to sub-millisecond misses early in the same
run. High hit rate ruled out "too many distinct types being queried" as the cause — the cost is
concentrated in individual first-time (uncached) calls into the delegate.

Tracing into SootUp's `ViewTypeHierarchy.subtypesOf` (`sootup.core.typehierarchy`, v2.0.0) found
the delegate implementation itself is non-linear in output size:

```java
private Stream<ClassType> visitSubgraph(Graph<Vertex, Edge> graph, Vertex vertex, boolean includeSelf) {
  Stream<ClassType> subgraph = includeSelf ? Stream.of(vertex.javaClassType) : Stream.empty();
  return Stream.concat(subgraph,
      graph.incomingEdgesOf(vertex).stream()
          .map(graph::getEdgeSource)
          .flatMap(directSubtype -> visitSubgraph(graph, directSubtype, true)));
}
```

Two compounding problems:

1. **No dedup / visited-set.** A type reachable via more than one path (diamond interface
   inheritance — `A extends B, C`; `B extends D`; `C extends D`) has its subtree re-walked once per
   incoming path, compounding with hierarchy depth/branching.
2. **Recursive `Stream.concat`/`flatMap` nesting.** Each recursion level wraps the result in
   another stream layer; pulling elements through a deeply/widely nested chain has well-documented
   quadratic-ish overhead in the JDK Stream implementation.

A modest classpath growth that widens or diamond-connects a handful of "hub" interfaces is enough
to make specific `subtypesOf` calls pathologically expensive, even though most calls stay cheap —
matching both the observed per-miss cost explosion and previously-observed "jumps from 27% to
completion" behavior (most calls are cheap; a few hub types dominate wall-clock time).

## Goal

Eliminate the non-linear cost of first-time (uncached) `subtypesOf` resolution, without changing
`CachingTypeHierarchy`'s public contract or touching SootUp itself.

## Approach

Replace the delegate call in `CachingTypeHierarchy.subtypesOf`
(`java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CachingTypeHierarchy.java:80`) with
an iterative BFS built on `delegate.directSubtypesOf(...)` plus a `HashSet` for visited-tracking.

`directSubtypesOf` is already used uncached elsewhere in this class (line 157-160, delegated
as-is) and is O(in-degree) per call — a single non-recursive stream over incoming graph edges. It's
a safe, cheap primitive to build our own traversal on, sidestepping SootUp's pathological
`visitSubgraph` entirely. A `HashSet<ClassType>` visited-set guarantees each subtype is discovered
and emitted exactly once, regardless of how many paths reach it in the underlying graph.

```java
private List<ClassType> computeSubtypes(ClassType root) {
  Set<ClassType> seen = new HashSet<>();
  List<ClassType> result = new ArrayList<>();
  Deque<ClassType> queue = new ArrayDeque<>(List.of(root));
  while (!queue.isEmpty()) {
    delegate.directSubtypesOf(queue.poll()).forEach(child -> {
      if (seen.add(child)) {
        result.add(child);
        queue.add(child);
      }
    });
  }
  return result;
}
```

`subtypesOf` then calls `computeSubtypes(t)` instead of `delegate.subtypesOf(t).toList()` inside
the existing `computeIfAbsent`, keeping the memoization behavior unchanged.

### Alternative considered and rejected

**Fix upstream in SootUp.** Rejected: SootUp is a third-party dependency (no fork currently
maintained); an upstream PR has an unknown/long turnaround. The existing `CachingTypeHierarchy`
decorator boundary already lets us route around the problem without touching SootUp, so there's no
need to wait on or maintain a fork.

## Scope

Single file changed: `CachingTypeHierarchy.java`. No changes to `CachedHierarchyJavaView`,
`CallGraphBuilder`, or any other caller — the decorator's public `TypeHierarchy` contract is
unchanged, and every other delegated method (`implementersOf`, `subclassesOf`, `superClassOf`,
etc.) is untouched.

## Testing

Extend the existing `CachingTypeHierarchyTest` with a synthetic diamond-shaped interface fixture:

- `A extends B, C`
- `B extends D`
- `C extends D`

Assert `subtypesOf(D)` returns `[B, C, A]` (or equivalent, order-independent) with no duplicates —
the correctness property the current SootUp delegate violates and that the BFS fix guarantees.
Correctness-only coverage; no timing/performance assertions (timing-based tests are
flaky/environment-dependent and the existing progress-logging output already gives visibility into
real-world wall-clock impact).
