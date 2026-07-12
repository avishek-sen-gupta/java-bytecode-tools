# CachingTypeHierarchy subtypesOf Performance Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix pathological slowdown in `buildcg`'s call-graph construction caused by SootUp's `ViewTypeHierarchy.subtypesOf` re-walking diamond-shaped interface hierarchies without deduplication.

**Architecture:** `CachingTypeHierarchy` (a `TypeHierarchy` decorator) currently memoizes results of `delegate.subtypesOf(type)` per `ClassType`, but the *first* (uncached) call into the delegate can be pathologically slow for types with diamond-shaped fan-in, because SootUp's implementation re-walks shared subtrees once per incoming path with no visited-set, compounded by recursive `Stream.concat`/`flatMap` nesting overhead. This plan replaces that single delegate call with an iterative BFS built on `delegate.directSubtypesOf(...)` (already O(in-degree), non-recursive, used uncached elsewhere in the class) plus a `HashSet` for dedup, entirely inside `CachingTypeHierarchy`. No other class changes.

**Tech Stack:** Java 21, JUnit 5, SootUp 2.0.0 (`sootup.core.typehierarchy.TypeHierarchy`).

## Global Constraints

- Single file changed: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CachingTypeHierarchy.java`. No changes to `CachedHierarchyJavaView`, `CallGraphBuilder`, or any other caller.
- `CachingTypeHierarchy`'s public `TypeHierarchy` contract is unchanged — only the internal implementation of `subtypesOf` changes.
- No static methods (project convention) — the BFS helper is a private instance method.
- Test coverage is correctness-only (no timing/performance assertions — those are flaky/environment-dependent).
- Formatter: google-java-format runs via pre-commit hook; no manual formatting needed beyond writing normal Java.

---

### Task 1: Add a failing test proving diamond-shaped fan-in produces duplicate subtypes today

**Files:**
- Modify: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CachingTypeHierarchyTest.java`

**Interfaces:**
- Consumes: existing `CachingTypeHierarchy(TypeHierarchy delegate)` constructor, existing `classType(String fqn)` helper (`CachingTypeHierarchyTest.java:16-18`).
- Produces: a new delegate fixture (`DiamondTypeHierarchy`) and test method that Task 2's implementation must satisfy.

- [ ] **Step 1: Write the failing test**

Add this delegate fixture and test method inside `CachingTypeHierarchyTest` (after the existing `CountingTypeHierarchy` inner class, e.g. right after line 85):

```java
  /**
   * A diamond-shaped interface hierarchy: A extends B, C; B extends D; C extends D. D has two
   * incoming paths to A (via B and via C), which is exactly the shape that triggers duplicate
   * re-traversal in SootUp's un-deduplicated {@code ViewTypeHierarchy.subtypesOf}.
   *
   * <p>{@code subtypesOf} throws, to prove the fix routes through {@code directSubtypesOf}
   * instead of calling the (pathological) delegate {@code subtypesOf} at all.
   */
  private class DiamondTypeHierarchy implements TypeHierarchy {
    @Override
    public Stream<ClassType> directSubtypesOf(ClassType type) {
      if (type.equals(dTop)) return Stream.of(bMid, cMid);
      if (type.equals(bMid)) return Stream.of(aBottom);
      if (type.equals(cMid)) return Stream.of(aBottom);
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> subtypesOf(ClassType type) {
      throw new UnsupportedOperationException(
          "subtypesOf must not be called on the delegate; CachingTypeHierarchy should build its "
              + "own traversal from directSubtypesOf");
    }

    @Override
    public Stream<ClassType> implementersOf(ClassType interfaceType) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> subclassesOf(ClassType classType) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> implementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public Optional<ClassType> superClassOf(ClassType classType) {
      return Optional.empty();
    }

    @Override
    public Stream<ClassType> directlyImplementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean isInterface(ClassType type) {
      return true;
    }

    @Override
    public Stream<ClassType> directlyExtendedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean contains(ClassType type) {
      return true;
    }

    @Override
    public java.util.Collection<ClassType> getLowestCommonAncestors(ClassType a, ClassType b) {
      return List.of();
    }
  }
```

Add these fields alongside the existing `iface`/`implA`/`implB` fields (e.g. right after line 22):

```java
  private final ClassType dTop = classType("com.example.diamond.D");
  private final ClassType bMid = classType("com.example.diamond.B");
  private final ClassType cMid = classType("com.example.diamond.C");
  private final ClassType aBottom = classType("com.example.diamond.A");
```

Add this test method (e.g. after `subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes`, around line 109):

```java
  @Test
  void subtypesOfHandlesDiamondFanInWithoutDuplicates() {
    DiamondTypeHierarchy delegate = new DiamondTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    List<ClassType> result = caching.subtypesOf(dTop).toList();

    assertEquals(
        Set.of(bMid, cMid, aBottom),
        new java.util.HashSet<>(result),
        "expected exactly B, C, A with no other types");
    assertEquals(
        3,
        result.size(),
        "expected no duplicate entries from diamond fan-in (A is reachable via both B and C), got: "
            + result);
  }
```

Add `import java.util.Set;` to the existing import block at the top of the file (alongside `java.util.List` and `java.util.Optional`, e.g. line 5-6).

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=CachingTypeHierarchyTest#subtypesOfHandlesDiamondFanInWithoutDuplicates`

Expected: FAIL — either a `UnsupportedOperationException` (current code calls `delegate.subtypesOf(t)` directly at `CachingTypeHierarchy.java:80`), which proves the delegate's buggy method is still being invoked.

- [ ] **Step 3: Commit**

```bash
git add java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CachingTypeHierarchyTest.java
git commit -m "test: pin down diamond-shaped subtype fan-in duplication bug"
```

---

### Task 2: Replace the delegate subtypesOf call with a dedup'd BFS over directSubtypesOf

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CachingTypeHierarchy.java:80` (the `computeIfAbsent` lambda inside `subtypesOf`)

**Interfaces:**
- Consumes: `delegate.directSubtypesOf(ClassType)` (existing `TypeHierarchy` method, already delegated uncached at `CachingTypeHierarchy.java:157-160`).
- Produces: `private List<ClassType> computeSubtypes(ClassType root)` — used only within `subtypesOf`, no other task depends on its signature.

- [ ] **Step 1: Add the BFS helper method**

Add this private method to `CachingTypeHierarchy`, directly above the existing `subtypesOf` method (before line 74):

```java
  /**
   * Computes all subtypes of {@code root} via breadth-first traversal of {@code
   * delegate.directSubtypesOf}, deduplicating with a visited set. SootUp's own {@code
   * ViewTypeHierarchy.subtypesOf} re-walks shared subtrees once per incoming path in
   * diamond-shaped hierarchies (no visited-set) and nests recursive {@code Stream.concat} calls,
   * both of which make it pathologically slow on wide/deep interface graphs. {@code
   * directSubtypesOf} is a single non-recursive pass over incoming graph edges, so building our
   * own traversal on top of it avoids both problems.
   */
  private List<ClassType> computeSubtypes(ClassType root) {
    Set<ClassType> seen = new HashSet<>();
    List<ClassType> result = new ArrayList<>();
    Deque<ClassType> queue = new ArrayDeque<>();
    queue.add(root);
    while (!queue.isEmpty()) {
      ClassType current = queue.poll();
      delegate
          .directSubtypesOf(current)
          .forEach(
              child -> {
                if (seen.add(child)) {
                  result.add(child);
                  queue.add(child);
                }
              });
    }
    return result;
  }
```

Update the import block at the top of the file (currently lines 1-12) to add:

```java
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashSet;
import java.util.Set;
```

(alongside the existing `java.util.Collection`, `java.util.List`, `java.util.Optional`).

- [ ] **Step 2: Wire the helper into subtypesOf**

In the existing `subtypesOf` method (`CachingTypeHierarchy.java:74-87`), change line 80 from:

```java
      cached = subtypesCache.computeIfAbsent(type, t -> delegate.subtypesOf(t).toList());
```

to:

```java
      cached = subtypesCache.computeIfAbsent(type, this::computeSubtypes);
```

- [ ] **Step 3: Run the new test to verify it passes**

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=CachingTypeHierarchyTest#subtypesOfHandlesDiamondFanInWithoutDuplicates`

Expected: PASS

- [ ] **Step 4: Run the full CachingTypeHierarchyTest suite to verify no regressions**

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=CachingTypeHierarchyTest`

Expected: PASS (all existing tests, including `subtypesOfCachesResultPerClassType` and `subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes`, must still pass — note these use `CountingTypeHierarchy`, whose `subtypesOf` is no longer called by the fix, but whose `directSubtypesOf` returns `Stream.empty()`, meaning `computeSubtypes(iface)` returns an empty list, not `[implA, implB]`. Since these tests assert against `List.of(implA, implB)`, they will need updating — see Step 5.)

- [ ] **Step 5: Update CountingTypeHierarchy fixture to reflect the new delegate contract**

The existing `CountingTypeHierarchy.subtypesOf` (`CachingTypeHierarchyTest.java:46-49`) is no longer called by the fix, and its `directSubtypesOf` (line 52-54) currently returns `Stream.empty()`, which would make `subtypesOfCachesResultPerClassType` and `subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes` fail (they expect `[implA, implB]`).

Update `CountingTypeHierarchy` (`CachingTypeHierarchyTest.java:25-85`) so `directSubtypesOf` counts calls and returns the fixture data, and `subtypesOf` is no longer relied upon:

```java
  private class CountingTypeHierarchy implements TypeHierarchy {
    final AtomicInteger subtypesOfCalls = new AtomicInteger();
    final AtomicInteger implementersOfCalls = new AtomicInteger();
    final AtomicInteger directSubtypesOfCalls = new AtomicInteger();

    @Override
    public Stream<ClassType> implementersOf(ClassType interfaceType) {
      implementersOfCalls.incrementAndGet();
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> subclassesOf(ClassType classType) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> implementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> subtypesOf(ClassType type) {
      subtypesOfCalls.incrementAndGet();
      return Stream.of(implA, implB);
    }

    @Override
    public Stream<ClassType> directSubtypesOf(ClassType type) {
      directSubtypesOfCalls.incrementAndGet();
      if (type.equals(iface)) return Stream.of(implA, implB);
      return Stream.empty();
    }

    @Override
    public Optional<ClassType> superClassOf(ClassType classType) {
      return Optional.empty();
    }

    @Override
    public Stream<ClassType> directlyImplementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean isInterface(ClassType type) {
      return true;
    }

    @Override
    public Stream<ClassType> directlyExtendedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean contains(ClassType type) {
      return true;
    }

    @Override
    public java.util.Collection<ClassType> getLowestCommonAncestors(ClassType a, ClassType b) {
      return List.of();
    }
  }
```

Then update the two affected tests to assert on `directSubtypesOfCalls` instead of `subtypesOfCalls`:

In `subtypesOfCachesResultPerClassType` (`CachingTypeHierarchyTest.java:87-98`), change line 97 from:

```java
    assertEquals(1, delegate.subtypesOfCalls.get(), "delegate should be queried only once");
```

to:

```java
    assertEquals(
        1, delegate.directSubtypesOfCalls.get(), "delegate should be queried only once");
```

In `subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes` (`CachingTypeHierarchyTest.java:100-109`), change line 108 from:

```java
    assertEquals(2, delegate.subtypesOfCalls.get());
```

to:

```java
    assertEquals(2, delegate.directSubtypesOfCalls.get());
```

(This test queries `iface` then `implA`. `computeSubtypes(iface)` calls `directSubtypesOf(iface)` once — returns `[implA, implB]`, both added to the BFS queue but the queue drains via further `directSubtypesOf` calls on `implA`/`implB` too. Since `CountingTypeHierarchy.directSubtypesOf` returns `Stream.empty()` for anything that isn't `iface`, those additional calls happen but contribute no new nodes — they still count. Recompute: `computeSubtypes(iface)` → 1 call for `iface` + 1 call each for `implA` and `implB` popped off the queue = 3 calls. `computeSubtypes(implA)` → 1 call for `implA` = 1 call. Total = 4, not 2.)

Correct the expected count to `4`:

```java
    assertEquals(4, delegate.directSubtypesOfCalls.get());
```

- [ ] **Step 6: Run the full CachingTypeHierarchyTest suite again to verify everything passes**

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=CachingTypeHierarchyTest`

Expected: PASS (all tests, including the diamond test from Task 1 and the updated tests from Step 5)

- [ ] **Step 7: Run the full bytecode-analysis module test suite to check for wider regressions**

Run: `cd java && mvn -pl bytecode-analysis test`

Expected: PASS (includes `CachedHierarchyJavaViewTest` and any `CallGraphBuilder`-related tests that exercise `CachingTypeHierarchy` indirectly)

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/CachingTypeHierarchy.java \
        java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/CachingTypeHierarchyTest.java
git commit -m "perf: replace delegate subtypesOf with dedup'd BFS over directSubtypesOf

SootUp's ViewTypeHierarchy.subtypesOf re-walks shared subtrees once per
incoming path in diamond-shaped interface hierarchies (no visited-set),
compounded by recursive Stream.concat/flatMap nesting overhead. A modest
classpath growth that widens or diamond-connects a few hub interfaces was
enough to make individual (uncached) subtypesOf calls take seconds despite
~99% cache hit rate overall. Building our own BFS on directSubtypesOf
(already O(in-degree), non-recursive) with a HashSet visited-set sidesteps
both problems without touching SootUp."
```

---

## Verification

After both tasks are complete:

1. Run the full test suite: `cd java && mvn test`
2. If you have access to a large real-world classpath that previously showed slow `subtypesOf` misses in the `[buildcg] subtypesOf: ...` progress logs, re-run `buildcg` against it and compare per-window elapsed time in the progress log output — window elapsed time per miss should no longer spike into multi-second territory as the run progresses.
