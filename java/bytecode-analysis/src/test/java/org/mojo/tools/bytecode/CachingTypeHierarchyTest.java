package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Optional;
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

  /** Counts invocations per method so tests can assert delegation and cache-hit behavior. */
  private class CountingTypeHierarchy implements TypeHierarchy {
    final AtomicInteger subtypesOfCalls = new AtomicInteger();
    final AtomicInteger implementersOfCalls = new AtomicInteger();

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
    assertEquals(1, delegate.subtypesOfCalls.get(), "delegate should be queried only once");
  }

  @Test
  void subtypesOfQueriesDelegateSeparatelyForDifferentClassTypes() {
    CountingTypeHierarchy delegate = new CountingTypeHierarchy();
    CachingTypeHierarchy caching = new CachingTypeHierarchy(delegate);

    caching.subtypesOf(iface);
    caching.subtypesOf(implA);

    assertEquals(2, delegate.subtypesOfCalls.get());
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
