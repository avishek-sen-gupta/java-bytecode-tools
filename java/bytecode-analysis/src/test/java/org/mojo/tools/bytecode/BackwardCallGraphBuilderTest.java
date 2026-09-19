package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Phase B and C: the backward walk to a fixpoint, and what it assembles.
 *
 * <p>The completeness property this relies on: if M is in the slice then M reaches a target, so
 * every caller of M also reaches that target and is also in the slice. Backward queries rooted
 * anywhere in the output are therefore complete, which is what lets consumers gate on mere
 * presence.
 */
class BackwardCallGraphBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String SINK_RECORD =
      "<com.example.app.BwSink: java.lang.String record(java.lang.String)>";
  private static final String LEAF_RUN = "<com.example.app.BwLeaf: java.lang.String run()>";
  private static final String DEEP_MIDDLE =
      "<com.example.app.BwDeepCaller: java.lang.String middle()>";
  private static final String DEEP_OUTER =
      "<com.example.app.BwDeepCaller: java.lang.String outer()>";
  private static final String RECURSIVE_LOOP =
      "<com.example.app.BwRecursive: java.lang.String loop(int)>";
  private static final String LAMBDA_ONLY =
      "<com.example.app.BwLambdaFixture: java.lang.String onlyViaMethodRef()>";
  private static final String STATIC_INIT_CLINIT =
      "<com.example.app.BwStaticInit: void <clinit>()>";
  private static final String INIT_SINK_MARK =
      "<com.example.app.BwInitSink: java.lang.String mark(java.lang.String)>";
  private static final String INIT_BASE_CLINIT = "<com.example.app.BwInitBase: void <clinit>()>";
  private static final String INIT_BY_NEW_GO =
      "<com.example.app.BwInitByNew: java.lang.Object go()>";
  private static final String INIT_BY_STATIC_CALL_GO =
      "<com.example.app.BwInitByStaticCall: java.lang.String go()>";
  private static final String STATIC_INIT_READ =
      "<com.example.app.BwStaticInit: java.lang.String read()>";
  private static final String STATIC_INIT_CTOR = "<com.example.app.BwStaticInit: void <init>()>";
  private static final String BOX_BRIDGE =
      "<com.example.app.BwStringBox: java.lang.Object unwrap(java.lang.Object)>";
  private static final String BOX_TYPED =
      "<com.example.app.BwStringBox: java.lang.String unwrap(java.lang.String)>";
  private static final String BOX_CALLER =
      "<com.example.app.BwBoxCaller: java.lang.Object go(com.example.app.BwBox)>";
  private static final String TWO_SITES =
      "<com.example.app.BwTwoSites: java.lang.String twice(boolean)>";

  private BackwardCallGraphBuilder builder() {
    return new BackwardCallGraphBuilder(new BytecodeTracer(CP, List.of("com.example.app"), null));
  }

  @Test
  void walksBackwardMoreThanOneLevel() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertTrue(result.graph().containsKey(DEEP_MIDDLE), "middle() calls BwLeaf.run()");
    assertTrue(result.graph().containsKey(DEEP_OUTER), "outer() calls middle(), two levels up");
    assertTrue(
        result.graph().getOrDefault(DEEP_OUTER, List.of()).contains(DEEP_MIDDLE),
        "the edge outer -> middle is a path edge and must be present");
  }

  @Test
  void recordsResolvedTargetsInSeededToAndLeavesSeededFromEmpty() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(List.of(SINK_RECORD), result.seededTo());
    assertEquals(List.of(), result.seededFrom(), "a backward slice has no forward roots");
  }

  @Test
  void aClassFqcnIsRejectedRatherThanExpandedIntoItsMethods() {
    var e =
        assertThrows(
            IllegalArgumentException.class,
            () -> builder().buildBackwardSlice(List.of("com.example.app.BwSink")));

    assertTrue(
        e.getMessage().contains("com.example.app.BwSink"),
        "the message names the offending spec: " + e.getMessage());
    assertTrue(
        e.getMessage().contains("method signature"),
        "and says what to write instead: " + e.getMessage());
  }

  @Test
  void aClassFqcnIsRejectedEvenWhenOtherTargetsResolve() {
    assertThrows(
        IllegalArgumentException.class,
        () -> builder().buildBackwardSlice(List.of(SINK_RECORD, "com.example.app.BwSink")),
        "silently dropping the class spec would hand back a slice missing what was asked for");
  }

  @Test
  void anExplicitStaticInitialiserTargetFindsWhatInitialisesTheClass() {
    var result = builder().buildBackwardSlice(List.of(STATIC_INIT_CLINIT));

    assertEquals(List.of(STATIC_INIT_CLINIT), result.seededTo());
    assertEquals(
        List.of(STATIC_INIT_CLINIT),
        result.graph().getOrDefault(STATIC_INIT_READ, List.of()),
        "read() touches the class's static field, which is what runs its initialiser");
  }

  @Test
  void aCallerReachingTheTargetOnlyThroughAStaticInitialiserIsFound() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(
        List.of(STATIC_INIT_CLINIT),
        result.graph().getOrDefault(STATIC_INIT_READ, List.of()),
        "read() reaches the sink only by triggering the initialiser that calls it -- the whole "
            + "point of inverting static-initialiser edges");
  }

  @Test
  void everyTriggerThatRunsAnInitialiserIsInverted() {
    var result = builder().buildBackwardSlice(List.of(INIT_SINK_MARK));

    assertEquals(
        List.of(INIT_BASE_CLINIT),
        result.graph().getOrDefault(INIT_BY_NEW_GO, List.of()),
        "instantiating a SUBCLASS runs the superclass initialiser -- new + fan-out in one");
    assertEquals(
        List.of(INIT_BASE_CLINIT),
        result.graph().getOrDefault(INIT_BY_STATIC_CALL_GO, List.of()).stream()
            .filter(c -> c.equals(INIT_BASE_CLINIT))
            .toList(),
        "a static call runs the declaring class's initialiser");
    assertEquals(
        List.of(INIT_BASE_CLINIT, INIT_SINK_MARK),
        result.graph().getOrDefault(INIT_BASE_CLINIT, List.of()),
        "the initialiser's own call to the sink is an ordinary edge, and its write to the static "
            + "field it initialises is a self-edge CHA also draws");
  }

  @Test
  void aStaticInitialiserAppearsAsACaller() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(
        List.of(SINK_RECORD, STATIC_INIT_CLINIT),
        result.graph().getOrDefault(STATIC_INIT_CLINIT, List.of()),
        "edges OUT of a <clinit> body are walked like any other method's -- and the self-edge is"
            + " not a bug: the initialiser WRITES the static field it is initialising, which counts"
            + " as touching the class, so CHA draws a loop. Verified against whole-program"
            + " buildcg.");
  }

  @Test
  void bridgeMethodsAreCollapsedOutOfTheSliceWithoutLosingTheEdge() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertFalse(
        result.graph().containsKey(BOX_BRIDGE),
        "a bridge is discovered as an ordinary caller, and collapse must then remove it -- an "
            + "uncollapsed bridge key also has no methodLines entry, because scanBodyExtras skips "
            + "bridges");
    assertEquals(
        List.of(BOX_TYPED),
        result.graph().getOrDefault(BOX_CALLER, List.of()),
        "the caller's edge THROUGH the bridge must land on the real override, not vanish with it");
    assertEquals(
        List.of(BOX_TYPED),
        List.copyOf(result.callsites().getOrDefault(BOX_CALLER, Map.of()).keySet()),
        "and the call site must be redirected with the edge, not left naming the bridge");
  }

  @Test
  void aCallersCallSitesAreOrderedByAscendingLineAndNotByStatementId() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    List<CallGraphBuilder.CallSiteRef> sites =
        result.callsites().getOrDefault(TWO_SITES, Map.of()).getOrDefault(SINK_RECORD, List.of());
    List<Integer> lines = sites.stream().map(CallGraphBuilder.CallSiteRef::line).toList();
    List<String> stmtIds = sites.stream().map(CallGraphBuilder.CallSiteRef::stmtId).toList();

    assertEquals(2, sites.size(), "twice() records through the sink on two distinct lines");
    assertEquals(
        lines.stream().sorted().toList(), lines, "ascending line is the emitted order: " + lines);
    // Not a fixture detail worth ignoring: in twice() the statement ids run DESCENDING while the
    // lines run ascending, so the assertion above is a real claim about which key is sorted on.
    // Ordering these by stmtId string is exactly how 14,039 wrong line numbers shipped (66c49d7).
    assertNotEquals(
        stmtIds.stream().sorted().toList(),
        stmtIds,
        "if these also happened to be in stmtId order the assertion above would prove nothing");
  }

  @Test
  void emitsOnlyPathEdges() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertEquals(
        List.of(LEAF_RUN),
        result.graph().getOrDefault(DEEP_MIDDLE, List.of()),
        "middle() calls only BwLeaf.run() on a path to the sink; a non-path callee here would "
            + "mean the walk emitted more than the slice");
  }

  @Test
  void terminatesThroughARecursiveCycle() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertTrue(result.graph().containsKey(RECURSIVE_LOOP), "loop() reaches the sink");
    assertTrue(
        result.graph().get(RECURSIVE_LOOP).contains(RECURSIVE_LOOP),
        "loop() calls itself, and that self-edge is on a path to the sink");
  }

  @Test
  void everyMethodInTheSliceHasALineRange() {
    var result = builder().buildBackwardSlice(List.of(SINK_RECORD));

    // Callers AND callees. Every target is a callee and nothing else, so checking only the key set
    // would leave the whole half that the body-scan scope reaches through `visited` unguarded. The
    // backward graph is project-only by construction, so no library callee needs excluding here.
    Set<String> missing =
        Stream.concat(
                result.graph().keySet().stream(),
                result.graph().values().stream().flatMap(List::stream))
            .filter(sig -> !result.methodLines().containsKey(sig))
            .collect(Collectors.toSet());

    assertTrue(
        result.graph().values().stream().flatMap(List::stream).anyMatch(SINK_RECORD::equals),
        "the target must appear as a callee, or the callee half of this check is vacuous");
    assertEquals(
        Set.of(), missing, "the body-scan scope must cover every method that is IN the graph");
  }

  @Test
  void aTargetWithNoCallersProducesAnEmptySliceRatherThanAnException() {
    var result = builder().buildBackwardSlice(List.of(LAMBDA_ONLY));

    assertEquals(List.of(LAMBDA_ONLY), result.seededTo(), "the target still resolved");
    assertEquals(Set.of(), result.graph().keySet(), "nothing calls it, and that is an answer");
  }

  @Test
  void aTargetSpecMatchingNothingIsAnError() {
    var e =
        assertThrows(
            IllegalArgumentException.class,
            () -> builder().buildBackwardSlice(List.of("com.example.app.NoSuchClassAtAll")));
    assertTrue(
        e.getMessage().contains("no target matched"),
        "the message must say what went wrong: " + e.getMessage());
  }

  @Test
  void producesByteIdenticalResultsAcrossRuns() {
    var first = builder().buildBackwardSlice(List.of(SINK_RECORD));
    var second = builder().buildBackwardSlice(List.of(SINK_RECORD));

    assertTrue(first.graph().size() > 1, "a one-entry slice would not exercise key ordering");
    // toString() on a LinkedHashMap renders INSERTION order, so these compare the sequence of keys
    // and not merely the mapping -- map equality would pass under any reordering.
    assertEquals(first.graph().toString(), second.graph().toString());
    assertEquals(first.callsites().toString(), second.callsites().toString());
    assertEquals(first.methodLines().toString(), second.methodLines().toString());

    // Two runs agreeing proves little on its own: the index is built in parallel, so an unsorted
    // key sequence would differ only SOMETIMES. Sortedness is the guarantee, and it fails every
    // time the sort is dropped.
    assertSorted(first.graph().keySet(), "graph callers");
    assertSorted(first.callsites().keySet(), "callsite callers");
    assertSorted(first.methodLines().keySet(), "methodLines");
    first.graph().forEach((caller, callees) -> assertSorted(callees, "callees of " + caller));
    first
        .callsites()
        .forEach((caller, sites) -> assertSorted(sites.keySet(), "sites of " + caller));
  }

  private void assertSorted(Collection<String> keys, String what) {
    assertEquals(keys.stream().sorted().toList(), List.copyOf(keys), what + " must be sorted");
  }
}
