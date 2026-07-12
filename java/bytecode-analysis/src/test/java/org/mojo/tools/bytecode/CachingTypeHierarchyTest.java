package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;
import sootup.java.core.JavaIdentifierFactory;

class CachingTypeHierarchyTest {

  private static ClassType classType(String fqn) {
    return JavaIdentifierFactory.getInstance().getClassType(fqn);
  }

  private final ClassType iface = classType("com.example.Dao");
  private final ClassType implA = classType("com.example.DaoImplA");
  private final ClassType implB = classType("com.example.DaoImplB");
  private final ClassType dTop = classType("com.example.diamond.D");
  private final ClassType bMid = classType("com.example.diamond.B");
  private final ClassType cMid = classType("com.example.diamond.C");
  private final ClassType aBottom = classType("com.example.diamond.A");

  /** Counts invocations per method so tests can assert delegation and cache-hit behavior. */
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

  /**
   * A diamond-shaped interface hierarchy: A extends B, C; B extends D; C extends D. D has two
   * incoming paths to A (via B and via C), which is exactly the shape that triggers duplicate
   * re-traversal in SootUp's un-deduplicated {@code ViewTypeHierarchy.subtypesOf}.
   *
   * <p>{@code subtypesOf} throws, to prove the fix routes through {@code directSubtypesOf} instead
   * of calling the (pathological) delegate {@code subtypesOf} at all.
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

  @Test
  void subtypesOfCachesResultPerClassType() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    List<ClassType> first = caching.subtypesOf(iface).toList();
    List<ClassType> second = caching.subtypesOf(iface).toList();

    assertEquals(List.of(implA, implB), first);
    assertEquals(List.of(implA, implB), second);
    assertEquals(
        3,
        delegate.directSubtypesOfCalls.get(),
        "BFS visits iface, implA, implB; second call hits cache");
  }

  @Test
  void subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    caching.subtypesOf(iface);
    caching.subtypesOf(implA);

    assertEquals(4, delegate.directSubtypesOfCalls.get());
  }

  /** A delegate whose directSubtypesOf takes a deterministic, non-zero amount of time. */
  private class SlowTypeHierarchy implements TypeHierarchy {
    private final long delayMs;

    SlowTypeHierarchy(long delayMs) {
      this.delayMs = delayMs;
    }

    @Override
    public Stream<ClassType> directSubtypesOf(ClassType type) {
      try {
        Thread.sleep(delayMs);
      } catch (InterruptedException e) {
        Thread.currentThread().interrupt();
      }
      return type.equals(iface) ? Stream.of(implA, implB) : Stream.empty();
    }

    @Override
    public Stream<ClassType> subtypesOf(ClassType type) {
      throw new UnsupportedOperationException();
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

  @Test
  void logsSlowMissWithTypeAndSubtypeCount() {
    SlowTypeHierarchy delegate = new SlowTypeHierarchy(5);
    // logIntervalCalls large enough to never trigger a periodic log; threshold 0 means any
    // positive elapsed time (guaranteed by the delegate's 5ms sleep) counts as slow.
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 10_000, 0);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertTrue(
        logged.contains("slow subtypesOf miss") && logged.contains(iface.toString()),
        "expected a slow-miss log line naming the queried type, got: " + logged);
    assertTrue(
        logged.contains("2 subtypes"), "expected the resolved subtype count, got: " + logged);
  }

  @Test
  void doesNotLogFastMissesAsSlow() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    // Threshold far above any realistic in-memory computation time.
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 10_000, 60_000);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertFalse(
        logged.contains("slow subtypesOf miss"),
        "expected no slow-miss log line for a fast miss, got: " + logged);
  }

  /** A delegate whose directSubtypesOf returns a configurable number of direct subtypes. */
  private class WideTypeHierarchy implements TypeHierarchy {
    private final List<ClassType> children;

    WideTypeHierarchy(int childCount) {
      this.children =
          java.util.stream.IntStream.range(0, childCount)
              .mapToObj(i -> classType("com.example.wide.Impl" + i))
              .collect(java.util.stream.Collectors.toList());
    }

    @Override
    public Stream<ClassType> directSubtypesOf(ClassType type) {
      return type.equals(iface) ? children.stream() : Stream.empty();
    }

    @Override
    public Stream<ClassType> subtypesOf(ClassType type) {
      throw new UnsupportedOperationException();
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

  @Test
  void logsLargeResultRegardlessOfSpeed() {
    WideTypeHierarchy delegate = new WideTypeHierarchy(5);
    // slowMissThreshold far above any realistic time, so only the size threshold can trigger.
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 10_000, 60_000, 3);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertTrue(
        logged.contains("large subtypesOf result") && logged.contains(iface.toString()),
        "expected a large-result log line naming the queried type, got: " + logged);
    assertTrue(
        logged.contains("5 subtypes"), "expected the resolved subtype count, got: " + logged);
  }

  @Test
  void doesNotLogSmallResultAsLarge() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    // Size threshold far above the 2 subtypes CountingTypeHierarchy returns.
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 10_000, 60_000, 1_000);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertFalse(
        logged.contains("large subtypesOf result"),
        "expected no large-result log line for a small result, got: " + logged);
  }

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

  @Test
  void nonSubtypesOfMethodsDelegateUncached() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    caching.implementersOf(iface);
    caching.implementersOf(iface);

    assertEquals(2, delegate.implementersOfCalls.get(), "non-cached methods delegate every call");
  }

  @Test
  void isInterfaceDelegatesToWrappedHierarchy() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    assertTrue(caching.isInterface(iface));
  }

  @Test
  void tracksTotalCallsAndCacheHits() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    caching.subtypesOf(iface); // miss
    caching.subtypesOf(iface); // hit
    caching.subtypesOf(implA); // miss

    assertEquals(3, caching.totalCalls());
    assertEquals(1, caching.cacheHits());
  }

  @Test
  void logsProgressEveryLogIntervalCalls() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 2);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
      caching.subtypesOf(implA);
      caching.subtypesOf(implB);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertTrue(
        logged.contains("subtypesOf") && logged.contains("2"),
        "expected a progress log line after 2 calls, got: " + logged);
  }

  @Test
  void progressLogIncludesPercentageWhenTotalTypesEstimateIsSet() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 1);
    caching.setTotalTypesEstimate(4);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface); // 1st distinct type cached: 1/4 = 25%
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertTrue(logged.contains("25%"), "expected a 25% progress figure, got: " + logged);
  }

  @Test
  void progressLogOmitsTypesResolvedPercentageWhenTotalTypesEstimateIsUnset() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 1);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
    } finally {
      System.setErr(originalErr);
    }

    String logged = captured.toString();
    assertFalse(
        logged.contains("of types resolved"),
        "expected no types-resolved percentage figure, got: " + logged);
  }

  @Test
  void progressLogReportsPerWindowStatsNotCumulative() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 3);
    ClassType implC = classType("com.example.DaoImplC");

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      // Window 1 (calls 1-3): 2 misses (iface, implA), 1 hit (iface again).
      caching.subtypesOf(iface);
      caching.subtypesOf(implA);
      caching.subtypesOf(iface);

      // Window 2 (calls 4-6): 1 miss (implC), 2 hits (implC again x2).
      caching.subtypesOf(implC);
      caching.subtypesOf(implC);
      caching.subtypesOf(implC);
    } finally {
      System.setErr(originalErr);
    }

    List<String> progressLines =
        captured.toString().lines().filter(l -> l.contains("subtypesOf")).toList();
    assertEquals(
        2, progressLines.size(), "expected exactly 2 progress lines, got: " + progressLines);

    String window1 = progressLines.get(0);
    assertTrue(window1.contains("3 calls total"), "window 1: " + window1);
    assertTrue(window1.contains("1 cache hits"), "window 1 cumulative hits: " + window1);
    assertTrue(window1.contains("2 misses"), "window 1 window misses: " + window1);
    assertTrue(window1.contains("33% hit rate"), "window 1 hit rate: " + window1);

    String window2 = progressLines.get(1);
    assertTrue(window2.contains("6 calls total"), "window 2: " + window2);
    assertTrue(window2.contains("3 cache hits"), "window 2 cumulative hits: " + window2);
    assertTrue(
        window2.contains("1 misses"),
        "window 2 should report only this window's 1 miss, not the cumulative 3: " + window2);
    assertTrue(window2.contains("67% hit rate"), "window 2 hit rate: " + window2);
  }

  @Test
  void logFinalProgressReportsPartialWindowNeverCoveredByPeriodicLog() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    // Interval of 10 means these 4 calls never trigger a periodic log on their own.
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 10);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface); // miss
      caching.subtypesOf(iface); // hit
      caching.subtypesOf(implA); // miss
      caching.subtypesOf(implA); // hit
      caching.logFinalProgress();
    } finally {
      System.setErr(originalErr);
    }

    List<String> progressLines =
        captured.toString().lines().filter(l -> l.contains("subtypesOf")).toList();
    assertEquals(
        1, progressLines.size(), "expected exactly 1 final progress line, got: " + progressLines);
    String line = progressLines.get(0);
    assertTrue(line.contains("4 calls total"), "final line calls: " + line);
    assertTrue(line.contains("2 cache hits"), "final line cumulative hits: " + line);
    assertTrue(line.contains("4 calls, 2 misses"), "final line window: " + line);
    assertTrue(line.contains("50% hit rate"), "final line hit rate: " + line);
  }

  @Test
  void logFinalProgressIsNoOpWhenPeriodicLogAlreadyCoveredEveryCall() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate, 2);

    java.io.ByteArrayOutputStream captured = new java.io.ByteArrayOutputStream();
    java.io.PrintStream originalErr = System.err;
    System.setErr(new java.io.PrintStream(captured));
    try {
      caching.subtypesOf(iface);
      caching.subtypesOf(implA); // triggers periodic log at call 2 (the interval)
      caching.logFinalProgress(); // nothing new since that log — should be a no-op
    } finally {
      System.setErr(originalErr);
    }

    List<String> progressLines =
        captured.toString().lines().filter(l -> l.contains("subtypesOf")).toList();
    assertEquals(
        1,
        progressLines.size(),
        "logFinalProgress should not duplicate a periodic log with nothing new to report, got: "
            + progressLines);
  }
}
