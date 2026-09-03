package org.mojo.tools.bytecode;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Deque;
import java.util.HashSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;

/**
 * Wraps a {@link TypeHierarchy} and memoizes {@link #subtypesOf(ClassType)} results.
 *
 * <p>SootUp's {@code ViewTypeHierarchy.subtypesOf} re-walks its type graph on every call with no
 * result cache. CHA's {@code resolveCall} calls it once per call site, so an interface with many
 * call sites (common in DI-heavy codebases) pays the full subtype-walk cost repeatedly for the same
 * target. {@code subtypesOf} is a pure function of the wrapped hierarchy's graph and the given
 * {@link ClassType}, so caching by {@link ClassType} is safe. Every other method delegates
 * uncached.
 *
 * <p>Also logs progress every {@code logIntervalCalls} calls, since CHA's worklist loop is
 * single-threaded and offers no other hook to observe a long-running build.
 */
public class CachingTypeHierarchy implements TypeHierarchy {

  private static final Logger log = LoggerFactory.getLogger(CachingTypeHierarchy.class);
  private static final int DEFAULT_LOG_INTERVAL_CALLS = 10_000;
  private static final long DEFAULT_SLOW_MISS_THRESHOLD_MS = 200;
  private static final int DEFAULT_LARGE_RESULT_THRESHOLD = 500;

  private final TypeHierarchy delegate;
  private final List<String> dispatchPrefixes;
  private final int logIntervalCalls;
  private final long slowMissThresholdMs;
  private final int largeResultThreshold;
  private final long startMs = System.currentTimeMillis();
  private final ConcurrentHashMap<ClassType, List<ClassType>> subtypesCache =
      new ConcurrentHashMap<>();
  private final AtomicLong totalCalls = new AtomicLong();
  private final AtomicLong cacheHits = new AtomicLong();
  private final AtomicLong outOfScope = new AtomicLong();
  private volatile long totalTypesEstimate = -1;

  // Progress logging is driven from subtypesOf, which CHA's single-threaded worklist loop calls
  // exclusively — safe to keep as plain fields rather than atomics.
  private long windowStartCalls;
  private long windowStartHits;
  private long windowStartOutOfScope;
  private long windowStartMs = startMs;

  public CachingTypeHierarchy(TypeHierarchy delegate) {
    this(delegate, List.of());
  }

  /**
   * @param dispatchPrefixes when non-empty, {@link #subtypesOf} answers EMPTY for any type outside
   *     these package prefixes. See {@link #subtypesOf} for what that buys and what it costs.
   */
  public CachingTypeHierarchy(TypeHierarchy delegate, List<String> dispatchPrefixes) {
    this(
        delegate,
        dispatchPrefixes,
        DEFAULT_LOG_INTERVAL_CALLS,
        DEFAULT_SLOW_MISS_THRESHOLD_MS,
        DEFAULT_LARGE_RESULT_THRESHOLD);
  }

  CachingTypeHierarchy(TypeHierarchy delegate, int logIntervalCalls) {
    this(
        delegate,
        List.of(),
        logIntervalCalls,
        DEFAULT_SLOW_MISS_THRESHOLD_MS,
        DEFAULT_LARGE_RESULT_THRESHOLD);
  }

  CachingTypeHierarchy(TypeHierarchy delegate, int logIntervalCalls, long slowMissThresholdMs) {
    this(
        delegate, List.of(), logIntervalCalls, slowMissThresholdMs, DEFAULT_LARGE_RESULT_THRESHOLD);
  }

  CachingTypeHierarchy(
      TypeHierarchy delegate,
      int logIntervalCalls,
      long slowMissThresholdMs,
      int largeResultThreshold) {
    this(delegate, List.of(), logIntervalCalls, slowMissThresholdMs, largeResultThreshold);
  }

  CachingTypeHierarchy(
      TypeHierarchy delegate,
      List<String> dispatchPrefixes,
      int logIntervalCalls,
      long slowMissThresholdMs,
      int largeResultThreshold) {
    this.delegate = delegate;
    this.dispatchPrefixes = List.copyOf(dispatchPrefixes);
    this.logIntervalCalls = logIntervalCalls;
    this.slowMissThresholdMs = slowMissThresholdMs;
    this.largeResultThreshold = largeResultThreshold;
  }

  public long totalCalls() {
    return totalCalls.get();
  }

  public long cacheHits() {
    return cacheHits.get();
  }

  /**
   * Sets the total number of distinct classpath types, used as an approximate denominator for the
   * progress percentage logged periodically. CHA's worklist is discovered dynamically, so there is
   * no exact "total work" figure — the fraction of classpath types whose subtype set has been
   * resolved (and cached) so far is a monotonic, if approximate, progress signal.
   */
  public void setTotalTypesEstimate(long totalTypesEstimate) {
    this.totalTypesEstimate = totalTypesEstimate;
  }

  /**
   * Computes all subtypes of {@code root} via breadth-first traversal of {@code
   * delegate.directSubtypesOf}, deduplicating with a visited set. SootUp's own {@code
   * ViewTypeHierarchy.subtypesOf} re-walks shared subtrees once per incoming path in diamond-shaped
   * hierarchies (no visited-set) and nests recursive {@code Stream.concat} calls, both of which
   * make it pathologically slow on wide/deep interface graphs. {@code directSubtypesOf} is a single
   * non-recursive pass over incoming graph edges, so building our own traversal on top of it avoids
   * both problems.
   */
  private boolean inDispatchScope(ClassType type) {
    String fqcn = type.getFullyQualifiedName();
    for (String p : dispatchPrefixes) {
      if (fqcn.startsWith(p)) {
        return true;
      }
    }
    return false;
  }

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

  /**
   * Cached subtypes of {@code type} — or NOTHING, when {@code dispatchPrefixes} is set and {@code
   * type} lies outside it.
   *
   * <p>That restriction is what makes CHA finish on a classpath with an application server on it,
   * and it also makes the result mean something. CHA resolves a virtual call by taking every
   * subtype of the receiver's DECLARED type and looking the sub-signature up on each. Caching helps
   * that only so far: the cache is hit ~99% of the time, yet a window of 10,000 call sites still
   * takes ~40 seconds, because SootUp's {@code resolveAllCallTargets} redoes the per-candidate
   * method lookup at every call site no matter where the candidate list came from. The cost is
   * therefore the SUM of subtype-set sizes over call sites, and on a corpus of deployables the big
   * sets are all library-rooted — {@code java.io.Serializable} alone resolves to 13,297 types.
   *
   * <p>Those are also the edges worth least. A single {@code Serializable}-typed receiver becomes
   * an edge to every implementation of that sub-signature in the program, so "reachable"
   * degenerates to "present" and a reachability question can no longer be answered at all.
   * Restricting expansion to project types keeps dispatch through the interfaces the project
   * declares — which is where a project's own polymorphism lives, DI and remote proxies included —
   * and drops it for {@code Object.toString} and {@code List.get}.
   *
   * <p>What this loses: a project class reached ONLY as an implementation of a library interface,
   * for instance a framework callback. Seed such classes as entry points instead; that is a sound
   * fix, since the framework really is calling them from outside the program.
   */
  @Override
  public Stream<ClassType> subtypesOf(ClassType type) {
    if (!dispatchPrefixes.isEmpty() && !inDispatchScope(type)) {
      outOfScope.incrementAndGet();
      long n = totalCalls.incrementAndGet();
      if (n % logIntervalCalls == 0) {
        logProgress(n);
      }
      return Stream.empty();
    }
    List<ClassType> cached = subtypesCache.get(type);
    if (cached != null) {
      cacheHits.incrementAndGet();
    } else {
      long missStartMs = System.currentTimeMillis();
      cached = subtypesCache.computeIfAbsent(type, this::computeSubtypes);
      logIfSlowMiss(type, cached.size(), System.currentTimeMillis() - missStartMs);
      logIfLargeResult(type, cached.size());
    }
    long calls = totalCalls.incrementAndGet();
    if (calls % logIntervalCalls == 0) {
      logProgress(calls);
    }
    return cached.stream();
  }

  /**
   * Logs the queried type and resolved subtype count for any miss slower than {@code
   * slowMissThresholdMs}, to identify which specific types are expensive to resolve. A high cache
   * hit rate can still mean minutes of wall-clock time if a handful of distinct types have very
   * large subtype sets — the periodic progress log alone can't distinguish "many cheap misses" from
   * "one enormous one".
   */
  private void logIfSlowMiss(ClassType type, int subtypeCount, long elapsedMs) {
    if (elapsedMs < slowMissThresholdMs) {
      return;
    }
    log.info(
        "[buildcg] slow subtypesOf miss: {} -> {} subtypes in {}ms", type, subtypeCount, elapsedMs);
  }

  /**
   * Logs the queried type and resolved subtype count whenever a result is large, regardless of how
   * fast it was resolved. {@code subtypesOf} is cached per type, but SootUp CHA's {@code
   * resolveAllCallTargets} is not cached at all — it re-does a per-candidate method lookup on every
   * call site, even when the candidate list came from our cache. A type with a large subtype set
   * can therefore still dominate wall-clock time via that uncached downstream cost, even though
   * every individual {@code subtypesOf} call is fast — a case the slow-miss log alone can't see,
   * since it only times this class's own traversal.
   */
  private void logIfLargeResult(ClassType type, int subtypeCount) {
    if (subtypeCount < largeResultThreshold) {
      return;
    }
    log.info("[buildcg] large subtypesOf result: {} -> {} subtypes", type, subtypeCount);
  }

  /**
   * Logs a final progress line covering any calls since the last periodic log, since the tail end
   * of a run (fewer than {@code logIntervalCalls} since the last periodic log) would otherwise
   * never be reported — CHA can finish mid-window. No-op if the last periodic log already covered
   * every call.
   */
  public void logFinalProgress() {
    long calls = totalCalls.get();
    if (calls == windowStartCalls) {
      return;
    }
    logProgress(calls);
  }

  /**
   * Logs both cumulative and since-last-log ("window") stats. The window figures are what actually
   * show whether the run is speeding up or slowing down — comparing cumulative numbers across log
   * lines requires computing that delta by hand.
   */
  private void logProgress(long calls) {
    long hits = cacheHits.get();
    long now = System.currentTimeMillis();

    long windowCalls = calls - windowStartCalls;
    long windowHits = hits - windowStartHits;
    // Out-of-scope calls are neither a hit nor a miss: nothing was looked up and nothing cached.
    long windowMisses = windowCalls - windowHits - (outOfScope.get() - windowStartOutOfScope);
    long windowElapsedMs = now - windowStartMs;
    long windowHitRatePercent = windowCalls == 0 ? 0 : Math.round(100.0 * windowHits / windowCalls);
    windowStartCalls = calls;
    windowStartHits = hits;
    windowStartOutOfScope = outOfScope.get();
    windowStartMs = now;

    log.info(
        "[buildcg] subtypesOf: {} calls total, {} cache hits{}{} | window: {} calls, {} misses, {}%"
            + " hit rate, {}ms | {}ms total elapsed",
        calls,
        hits,
        dispatchPrefixes.isEmpty() ? "" : ", " + outOfScope.get() + " out of dispatch scope",
        progressPercentageSuffix(),
        windowCalls,
        windowMisses,
        windowHitRatePercent,
        windowElapsedMs,
        now - startMs);
  }

  private String progressPercentageSuffix() {
    if (totalTypesEstimate <= 0) {
      return "";
    }
    long percent = Math.round(100.0 * subtypesCache.size() / totalTypesEstimate);
    return " (~" + percent + "% of types resolved)";
  }

  @Override
  public Stream<ClassType> implementersOf(ClassType interfaceType) {
    return delegate.implementersOf(interfaceType);
  }

  @Override
  public Stream<ClassType> subclassesOf(ClassType classType) {
    return delegate.subclassesOf(classType);
  }

  @Override
  public Stream<ClassType> implementedInterfacesOf(ClassType type) {
    return delegate.implementedInterfacesOf(type);
  }

  @Override
  public Stream<ClassType> directSubtypesOf(ClassType type) {
    return delegate.directSubtypesOf(type);
  }

  @Override
  public Optional<ClassType> superClassOf(ClassType classType) {
    return delegate.superClassOf(classType);
  }

  @Override
  public Stream<ClassType> directlyImplementedInterfacesOf(ClassType type) {
    return delegate.directlyImplementedInterfacesOf(type);
  }

  @Override
  public boolean isInterface(ClassType type) {
    return delegate.isInterface(type);
  }

  @Override
  public Stream<ClassType> directlyExtendedInterfacesOf(ClassType type) {
    return delegate.directlyExtendedInterfacesOf(type);
  }

  @Override
  public boolean contains(ClassType type) {
    return delegate.contains(type);
  }

  @Override
  public Collection<ClassType> getLowestCommonAncestors(ClassType a, ClassType b) {
    return delegate.getLowestCommonAncestors(a, b);
  }
}
