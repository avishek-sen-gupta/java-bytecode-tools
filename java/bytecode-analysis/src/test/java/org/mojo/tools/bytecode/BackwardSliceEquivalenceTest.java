package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.file.Paths;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * The gate: a backward slice must equal the ancestors of the same target in the WHOLE-PROGRAM CHA
 * graph, field for field.
 *
 * <p>The expected side comes from SootUp's own CHA via {@link CallGraphBuilder}, never from {@link
 * BackwardCallGraphBuilder}. A gate keyed on the assumption it is checking confirms anything — and
 * a missed inverse rule in {@link BackwardResolver} shows up here as MISSING CALLERS, which is
 * precisely the failure this whole design risks.
 *
 * <h2>Why the expected side deletes edges INTO a {@code <clinit>}</h2>
 *
 * <p>SootUp's whole-program graph is built from two independent sources. {@code
 * ClassHierarchyAnalysisAlgorithm.resolveCall} turns each invoke expression into edges — that is
 * the function {@link BackwardResolver} inverts. {@code
 * AbstractCallGraphAlgorithm.resolveAllStaticInitializerCalls} adds a second family of edges that
 * never passes through {@code resolveCall} at all: it fires on a {@code JStaticFieldRef}, a {@code
 * JStaticInvokeExpr} or a {@code new}, and draws an edge into the static initialiser of the
 * referenced class and of every superclass. A field read and an object creation are not invoke
 * expressions, so {@link CallSiteIndex} never records them and no backward rule could recover them.
 *
 * <p>The consequence is larger than "do not use a {@code <clinit>} as a target". Because {@code X
 * -> <clinit> -> ... -> T} makes {@code X} a whole-program ancestor of {@code T} through an edge
 * the backward walk cannot traverse, a naive reverse BFS diverges whenever a {@code <clinit>} lies
 * ANYWHERE on a path to the target. Deleting edges into {@code <clinit>} from the expected side
 * leaves exactly the sub-graph {@code resolveCall} produces, which is exactly what the backward
 * chain inverts. Edges OUT of a {@code <clinit>} body are ordinary invokes and are KEPT, so a
 * static initialiser still has to show up as a caller.
 *
 * <p>This is a scoping of the claim, not a weakening of the comparison: the gate proves {@link
 * BackwardResolver} is the exhaustive inverse of {@code resolveCall}, and proves NOTHING about
 * static-initialiser edges. Those remain uncovered by any gate.
 *
 * <p>The exclusion is exercised rather than assumed — {@link
 * #theFixtureActuallyContainsAClinitEdge} fails if the fixture stops containing an edge into a
 * {@code <clinit>} whose removal changes an expected ancestor set, which would make this exclusion
 * untested belief.
 *
 * <p>Each target is gated alone AND all of them are gated as one multi-seeded slice, because the
 * public API takes a list and the merge that a list triggers is reached by nothing else.
 *
 * <p>Every assertion prints its population beside its verdict. A bare zero is a claim, not a
 * result.
 */
class BackwardSliceEquivalenceTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private static final String PROJECT_PREFIX = "com.example.app";

  /** The {@code <clinit>} sub-signature as it appears inside a rendered method signature. */
  private static final String CLINIT_SUBSIGNATURE = ": void <clinit>()";

  private static final String EDGE_ARROW = " -> ";

  /**
   * The target list is chosen so that disabling ANY ONE of {@link BackwardResolver}'s five inverse
   * rules turns the gate red. The first three exercise the {@code Bw*} fixture written for this
   * feature; {@code JdbcOrderRepository.findById} is a PRE-EXISTING fixture method, so at least one
   * target was not chosen by the author of the classes the gate runs against.
   *
   * <p>{@code BwDefaultTag.tag} and {@code BwTaskBase.task} are here because without them the gate
   * was measurably blind. {@code BwDefaultTag.tag} is the only target whose caller key ({@code
   * BwTagBase}) comes solely from the default-method rule, and {@code BwTaskBase.task} the only one
   * whose caller key ({@code BwRunnableIface}) comes solely from the second interface dispatch.
   * Deleting either rule with the first four targets alone left every assertion green.
   *
   * <p>{@code JdbcOrderRepository.save} earns its place in the multi-target case rather than the
   * single-target ones: {@code OrderService.processOrder} calls it AND {@code findById}, so it is
   * the one pair in this list that gives a single caller two different path callees from two
   * different target walks. Without it {@link
   * #backwardSliceSeededWithEveryTargetAtOnceEqualsTheUnionOfTheirAncestors} could not observe the
   * per-caller merge at all — measured, not assumed: that assertion failed with an empty result
   * before this target was added.
   */
  private static final List<String> TARGETS =
      List.of(
          "<com.example.app.BwSink: java.lang.String record(java.lang.String)>",
          "<com.example.app.BwSink: java.lang.String stat()>",
          "<com.example.app.BwParent: java.lang.String run2()>",
          "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
          "<com.example.app.JdbcOrderRepository: void save(java.lang.String)>",
          "<com.example.app.BwDefaultTag: java.lang.String tag()>",
          "<com.example.app.BwTaskBase: java.lang.String task()>");

  /** Every field of a slice that is derivable from either builder's result. */
  private record Slice(
      Set<String> callers,
      Set<String> edges,
      Map<String, List<CallGraphBuilder.CallSiteRef>> sites,
      Map<String, CallGraphBuilder.MethodLineRange> methodLines) {}

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of(PROJECT_PREFIX), null);
  }

  private CallGraphBuilder.CallGraphResult wholeProgram() {
    return new CallGraphBuilder(tracer()).buildCallGraph();
  }

  private CallGraphBuilder.CallGraphResult backwardSlice(List<String> targets) {
    return new BackwardCallGraphBuilder(tracer()).buildBackwardSlice(targets);
  }

  private String edge(String caller, String callee) {
    return caller + EDGE_ARROW + callee;
  }

  private boolean isClinit(String signature) {
    return signature.contains(CLINIT_SUBSIGNATURE);
  }

  /**
   * The reverse adjacency of the whole-program graph. {@code keepClinitInEdges} exists only so
   * {@link #theFixtureActuallyContainsAClinitEdge} can show that the exclusion changes something.
   */
  private Map<String, Set<String>> callersOf(
      Map<String, List<String>> graph, boolean keepClinitInEdges) {
    Map<String, Set<String>> reverse = new HashMap<>();
    graph.forEach(
        (caller, callees) ->
            callees.stream()
                .filter(callee -> keepClinitInEdges || !isClinit(callee))
                .forEach(
                    callee -> reverse.computeIfAbsent(callee, k -> new HashSet<>()).add(caller)));
    return reverse;
  }

  /**
   * Ancestors of {@code targets} in a whole-program graph, by reverse BFS from all of them at once.
   * Derived from SootUp's CHA alone; it never touches {@link BackwardCallGraphBuilder}.
   *
   * <p>One seed or many is the same walk, which is the point: reverse reachability from a set of
   * seeds IS the union of the per-seed reachabilities, so the expected side of a multi-target slice
   * needs no separate derivation and cannot drift from the single-target one.
   */
  private Slice expectedFor(CallGraphBuilder.CallGraphResult whole, List<String> targets) {
    Map<String, Set<String>> callersOf = callersOf(whole.graph(), false);

    Set<String> ancestors = new HashSet<>();
    Set<String> edges = new HashSet<>();
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = new HashMap<>();
    Deque<String> queue = new ArrayDeque<>(targets);
    Set<String> seen = new HashSet<>(targets);
    while (!queue.isEmpty()) {
      String node = queue.poll();
      for (String caller : callersOf.getOrDefault(node, Set.of())) {
        ancestors.add(caller);
        edges.add(edge(caller, node));
        sites.put(
            edge(caller, node),
            whole.callsites().getOrDefault(caller, Map.of()).getOrDefault(node, List.of()));
        if (seen.add(caller)) queue.add(caller);
      }
    }
    return new Slice(ancestors, edges, sites, lineRangesOver(whole, ancestors, targets));
  }

  /**
   * The slice's body-scan scope is every method the walk visited — the ancestors and the targets
   * themselves. A bridge method is visited but carries no line range, so it is absent from both
   * sides by construction rather than by filtering.
   */
  private Map<String, CallGraphBuilder.MethodLineRange> lineRangesOver(
      CallGraphBuilder.CallGraphResult whole, Set<String> ancestors, List<String> targets) {
    return Stream.concat(ancestors.stream(), targets.stream())
        .distinct()
        .filter(whole.methodLines()::containsKey)
        .collect(
            Collectors.toMap(
                method -> method, whole.methodLines()::get, (a, b) -> a, LinkedHashMap::new));
  }

  private Slice actualFor(CallGraphBuilder.CallGraphResult slice) {
    Set<String> edges =
        slice.graph().entrySet().stream()
            .flatMap(e -> e.getValue().stream().map(callee -> edge(e.getKey(), callee)))
            .collect(Collectors.toSet());
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites =
        slice.callsites().entrySet().stream()
            .flatMap(
                outer ->
                    outer.getValue().entrySet().stream()
                        .map(
                            inner ->
                                Map.entry(edge(outer.getKey(), inner.getKey()), inner.getValue())))
            .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));
    return new Slice(Set.copyOf(slice.graph().keySet()), edges, sites, slice.methodLines());
  }

  private Set<String> difference(Set<String> a, Set<String> b) {
    return a.stream().filter(x -> !b.contains(x)).collect(Collectors.toSet());
  }

  /**
   * Every edge whose call-site list differs, with both sides, so a failure names the values.
   *
   * <p>This iterates the EXPECTED edges rather than comparing the two key sets, and that is
   * deliberate rather than an oversight. The whole-program {@code callsites} map is intentionally
   * unfiltered — it records library targets that never appear in {@code graph} — so the two key
   * sets cannot be equal even when the slice is perfect. What makes the compromise safe is that the
   * edge SETS are asserted equal first, so an edge present on one side only has already failed by
   * the time this runs; the only thing invisible here is a {@code callsites} entry in the slice for
   * an edge that is absent from the slice's own {@code graph}.
   */
  private Map<String, String> callSiteMismatches(Slice expected, Slice actual) {
    return expected.edges().stream()
        .filter(e -> !expected.sites().get(e).equals(actual.sites().get(e)))
        .collect(
            Collectors.toMap(
                e -> e,
                e ->
                    "expected "
                        + expected.sites().get(e)
                        + " but slice had "
                        + actual.sites().get(e)));
  }

  private Map<String, String> lineRangeMismatches(Slice expected, Slice actual) {
    return Stream.concat(
            expected.methodLines().keySet().stream(), actual.methodLines().keySet().stream())
        .distinct()
        .filter(m -> !Objects.equals(expected.methodLines().get(m), actual.methodLines().get(m)))
        .collect(
            Collectors.toMap(
                m -> m,
                m ->
                    "expected "
                        + expected.methodLines().get(m)
                        + " but slice had "
                        + actual.methodLines().get(m)));
  }

  /** What one comparison actually looked at. Every count printed carries its denominator. */
  private record Population(int callers, int edges, int refs, int ranges) {}

  /**
   * The six comparisons, run identically for a one-target slice and for a many-target one. Sharing
   * this is what stops the multi-target case from quietly checking less than the single-target one.
   */
  private Population assertEquivalent(String label, Slice expected, Slice actual) {
    assertEquals(
        Set.of(),
        difference(expected.callers(), actual.callers()),
        "callers the whole-program graph has and the backward slice MISSED, for " + label);
    assertEquals(
        Set.of(),
        difference(actual.callers(), expected.callers()),
        "callers the backward slice INVENTED, for " + label);
    assertEquals(
        Set.of(), difference(expected.edges(), actual.edges()), "path edges missed, for " + label);
    assertEquals(
        Set.of(),
        difference(actual.edges(), expected.edges()),
        "path edges invented, for " + label);
    assertEquals(
        Map.of(),
        callSiteMismatches(expected, actual),
        "call sites differ -- stmtId AND line, not just presence -- for " + label);
    assertEquals(
        Map.of(),
        lineRangeMismatches(expected, actual),
        "method line ranges differ over the slice, for " + label);

    Population population =
        new Population(
            expected.callers().size(),
            expected.edges().size(),
            expected.edges().stream().mapToInt(e -> expected.sites().get(e).size()).sum(),
            expected.methodLines().size());
    System.out.printf(
        "equivalence gate: %s -- 0 mismatched / %d callers, %d edges, %d call-site refs, "
            + "%d method line ranges compared%n",
        label, population.callers(), population.edges(), population.refs(), population.ranges());
    assertTrue(
        population.callers() > 0
            && population.edges() > 0
            && population.refs() > 0
            && population.ranges() > 0,
        "this comparison looked at nothing and so proves nothing -- "
            + label
            + " has "
            + population);
    return population;
  }

  @Test
  void backwardSliceEqualsWholeProgramAncestorsForEveryTarget() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();

    List<Population> populations =
        TARGETS.stream()
            .map(
                target ->
                    assertEquivalent(
                        target,
                        expectedFor(whole, List.of(target)),
                        actualFor(backwardSlice(List.of(target)))))
            .toList();

    System.out.printf(
        "equivalence gate TOTAL: 0 mismatched / %d callers, %d edges, %d call-site refs, "
            + "%d method line ranges compared across %d targets%n",
        populations.stream().mapToInt(Population::callers).sum(),
        populations.stream().mapToInt(Population::edges).sum(),
        populations.stream().mapToInt(Population::refs).sum(),
        populations.stream().mapToInt(Population::ranges).sum(),
        TARGETS.size());
  }

  /**
   * Seeding the walk with every target at once. The public API takes a {@code List<String>} and the
   * CLI will expose it as a repeatable {@code --to}, so this is the normal case for a real user,
   * not an edge case — yet the merge it triggers (one shared {@code visited} set, one per-caller
   * call-site map, one {@code methodLines} scope) is reached by nothing else in the suite.
   *
   * <p>Two properties beyond plain equivalence are asserted, because either failing would leave the
   * comparison technically green while the merge had collapsed: the combined slice must be strictly
   * larger than the biggest single-target one, and some caller must have gained callees it does not
   * have in any single-target slice — which is the merge, observed rather than assumed.
   */
  @Test
  void backwardSliceSeededWithEveryTargetAtOnceEqualsTheUnionOfTheirAncestors() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();
    CallGraphBuilder.CallGraphResult combinedSlice = backwardSlice(TARGETS);

    Population combined =
        assertEquivalent(
            "all " + TARGETS.size() + " targets at once",
            expectedFor(whole, TARGETS),
            actualFor(combinedSlice));

    int largestSingle =
        TARGETS.stream()
            .mapToInt(target -> expectedFor(whole, List.of(target)).edges().size())
            .max()
            .orElseThrow();
    assertTrue(
        combined.edges() > largestSingle,
        "the union collapsed: seeding all "
            + TARGETS.size()
            + " targets produced "
            + combined.edges()
            + " edges, no more than the largest single-target slice's "
            + largestSingle
            + ", so this case proves no more than that one already did");

    Map<String, List<String>> merged = calleesGainedByMerging(combinedSlice);
    assertNotEquals(
        Map.of(),
        merged,
        "no caller in the combined slice has a callee it lacks in every single-target slice, so "
            + "the per-caller merge in walkBackward is never exercised and a target's entries "
            + "overwriting another's would go unnoticed");
    System.out.printf(
        "equivalence gate MERGE: %d caller(s) gained callees only by merging targets: %s%n",
        merged.size(), merged);
  }

  /**
   * Callers whose combined-slice callee list is strictly bigger than their callee list in any one
   * single-target slice. Non-empty means entries from different target walks were merged into one
   * caller rather than one overwriting another.
   */
  private Map<String, List<String>> calleesGainedByMerging(
      CallGraphBuilder.CallGraphResult combinedSlice) {
    Map<String, Set<String>> perTargetBest = new HashMap<>();
    TARGETS.forEach(
        target ->
            backwardSlice(List.of(target))
                .graph()
                .forEach(
                    (caller, callees) ->
                        perTargetBest.merge(
                            caller, Set.copyOf(callees), (a, b) -> a.size() >= b.size() ? a : b)));

    return combinedSlice.graph().entrySet().stream()
        .filter(e -> e.getValue().size() > perTargetBest.getOrDefault(e.getKey(), Set.of()).size())
        .collect(
            Collectors.toMap(
                Map.Entry::getKey,
                e ->
                    e.getValue().stream()
                        .filter(c -> !perTargetBest.getOrDefault(e.getKey(), Set.of()).contains(c))
                        .toList()));
  }

  /**
   * The exclusion of edges into {@code <clinit>} is load-bearing, so it must be observable. If the
   * fixture ever stops containing such an edge on a path to a target, the exclusion becomes an
   * untested belief and this fails rather than passing silently.
   */
  @Test
  void theFixtureActuallyContainsAClinitEdge() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();

    Set<String> clinitEdges =
        whole.graph().entrySet().stream()
            .flatMap(
                e -> e.getValue().stream().filter(this::isClinit).map(c -> edge(e.getKey(), c)))
            .collect(Collectors.toSet());
    assertNotEquals(
        Set.of(),
        clinitEdges,
        "no edge into a <clinit> exists in the whole-program graph, so excluding them is "
            + "untested belief -- the fixture no longer covers the divergence it was built for");

    Map<String, Set<String>> withClinit = callersOf(whole.graph(), true);
    Set<String> difference =
        TARGETS.stream()
            .flatMap(
                target ->
                    difference(
                            reachableVia(withClinit, target),
                            expectedFor(whole, List.of(target)).callers())
                        .stream()
                        .map(caller -> edge(caller, target)))
            .collect(Collectors.toSet());
    assertNotEquals(
        Set.of(),
        difference,
        "keeping edges into <clinit> changed no expected ancestor set across "
            + TARGETS.size()
            + " targets, so the exclusion is a no-op here and proves nothing");
  }

  private Set<String> reachableVia(Map<String, Set<String>> callersOf, String target) {
    Set<String> ancestors = new HashSet<>();
    Deque<String> queue = new ArrayDeque<>(List.of(target));
    Set<String> seen = new HashSet<>(List.of(target));
    while (!queue.isEmpty()) {
      String node = queue.poll();
      for (String caller : callersOf.getOrDefault(node, Set.of())) {
        ancestors.add(caller);
        if (seen.add(caller)) queue.add(caller);
      }
    }
    return ancestors;
  }

  /**
   * Mutation of the comparison's INPUT: a caller removed from the actual side must surface as
   * exactly that caller missing. Proves the caller comparison is not comparing empty against empty.
   */
  @Test
  void theGateReportsAMissingCaller() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();
    String target = TARGETS.get(0);
    Slice expected = expectedFor(whole, List.of(target));
    Slice actual = actualFor(backwardSlice(List.of(target)));

    String dropped = actual.callers().stream().sorted().findFirst().orElseThrow();
    Set<String> mutilated = difference(actual.callers(), Set.of(dropped));

    assertEquals(
        Set.of(dropped),
        difference(expected.callers(), mutilated),
        "dropping one caller must surface as exactly that caller missing -- if this reports an "
            + "empty difference, the comparison is comparing nothing");
  }

  /** Mutation of the comparison's INPUT: a dropped edge must surface as exactly that edge. */
  @Test
  void theGateReportsAMissingEdge() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();
    String target = TARGETS.get(0);
    Slice expected = expectedFor(whole, List.of(target));
    Slice actual = actualFor(backwardSlice(List.of(target)));

    String dropped = actual.edges().stream().sorted().findFirst().orElseThrow();
    Set<String> mutilated = difference(actual.edges(), Set.of(dropped));

    assertEquals(
        Set.of(dropped),
        difference(expected.edges(), mutilated),
        "dropping one path edge must surface as exactly that edge missing");
  }

  /**
   * Mutation of the comparison's INPUT: shifting a line by one, with the stmtId untouched, must be
   * reported. The identity of a call site is its stmtId, so a comparison keyed on identity alone
   * would be blind here — that blindness is how 14,039 wrong line numbers once shipped.
   */
  @Test
  void theGateReportsACorruptedLineNumberWithTheStatementIdUntouched() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();
    String target = TARGETS.get(0);
    Slice expected = expectedFor(whole, List.of(target));
    Slice actual = actualFor(backwardSlice(List.of(target)));

    // The edge is chosen from ACTUAL, because ACTUAL is what gets corrupted: picking it by a
    // non-null line on the expected side would let the shift below be a silent no-op.
    String edge =
        actual.edges().stream()
            .sorted()
            .filter(e -> actual.sites().get(e).stream().anyMatch(ref -> ref.line() != null))
            .findFirst()
            .orElseThrow(
                () ->
                    new AssertionError(
                        "no call site on any path edge to "
                            + target
                            + " carries a line, so a line-corruption test would prove nothing"));

    Map<String, List<CallGraphBuilder.CallSiteRef>> corrupted = new HashMap<>(actual.sites());
    corrupted.put(
        edge,
        actual.sites().get(edge).stream()
            .map(
                ref ->
                    new CallGraphBuilder.CallSiteRef(
                        ref.stmtId(), ref.line() == null ? null : ref.line() + 1))
            .toList());
    Slice shifted = new Slice(actual.callers(), actual.edges(), corrupted, actual.methodLines());

    assertEquals(
        Set.of(edge),
        callSiteMismatches(expected, shifted).keySet(),
        "a one-line shift with the same stmtId must be reported on exactly that edge, or the "
            + "line field is unchecked");
  }

  /**
   * Mutation of the comparison's INPUT: a method line range must be compared, not merely present.
   */
  @Test
  void theGateReportsACorruptedMethodLineRange() {
    CallGraphBuilder.CallGraphResult whole = wholeProgram();
    String target = TARGETS.get(0);
    Slice expected = expectedFor(whole, List.of(target));
    Slice actual = actualFor(backwardSlice(List.of(target)));

    String method = actual.methodLines().keySet().stream().sorted().findFirst().orElseThrow();
    Map<String, CallGraphBuilder.MethodLineRange> corrupted = new HashMap<>(actual.methodLines());
    CallGraphBuilder.MethodLineRange good = corrupted.get(method);
    corrupted.put(
        method, new CallGraphBuilder.MethodLineRange(good.lineStart(), good.lineEnd() + 1));
    Slice shifted = new Slice(actual.callers(), actual.edges(), actual.sites(), corrupted);

    assertEquals(
        Set.of(method),
        lineRangeMismatches(expected, shifted).keySet(),
        "a one-line shift in a method's range must be reported on exactly that method");
  }
}
