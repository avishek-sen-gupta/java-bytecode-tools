package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

class CallGraphBuilderCallSitesTest {

  private static CallGraphBuilder.CallGraphResult result;

  @BeforeAll
  static void buildOnce() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BytecodeTracer tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
    result = new CallGraphBuilder(tracer).buildCallGraph();
  }

  private static final String CALLER =
      "<com.example.app.BwUnimplementedCaller: java.lang.String save(java.lang.String)>";
  private static final String UNIMPLEMENTED =
      "<com.example.app.BwUnimplemented: java.lang.String persist(java.lang.String)>";

  @Test
  void anInvokeChaCannotResolveIsStillRecordedAgainstItsDeclaredTarget() {
    // CHA is defined over runtime targets: an interface nothing implements resolves to the empty
    // set, so before declaredOnly the invoke at BwUnimplementedCaller.save left NO trace anywhere
    // -- not in callees, not in callsites. A caller of a mapper whose implementation is generated
    // at runtime was indistinguishable from a caller that made no call at all.
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = result.callsites().get(CALLER);
    assertNotNull(sites, "the caller has no call sites at all");
    List<CallGraphBuilder.CallSiteRef> refs = sites.get(UNIMPLEMENTED);
    assertNotNull(refs, "no call site recorded against the declared interface method");
    assertEquals(
        List.of(Boolean.TRUE),
        refs.stream().map(CallGraphBuilder.CallSiteRef::declaredOnly).toList(),
        "the declared target must be marked, or it is indistinguishable from a resolved call");

    // callees drives reachability and must not gain a bodiless target.
    assertFalse(
        result.graph().getOrDefault(CALLER, List.of()).contains(UNIMPLEMENTED),
        "a method with no body must never become a callee");
  }

  @Test
  void aResolvedDispatchRecordsBothTheDeclaredTargetAndTheImplementation() {
    // BwBox IS implemented, by BwStringBox. Every dispatch site records what the bytecode wrote
    // as well as what CHA resolved, so declaredOnly means "the declared target", never
    // "unimplemented" -- a statement is a gap only when ALL of its targets are declaredOnly.
    String caller = "<com.example.app.BwBoxCaller: java.lang.Object go(com.example.app.BwBox)>";
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = result.callsites().get(caller);
    assertNotNull(sites, "the caller has no call sites at all");
    assertTrue(
        sites.keySet().stream().anyMatch(t -> t.startsWith("<com.example.app.BwBox:")),
        "the declared interface method is not recorded: " + sites.keySet());
    assertTrue(
        sites.keySet().stream().anyMatch(t -> t.startsWith("<com.example.app.BwStringBox:")),
        "the resolved implementation is not recorded: " + sites.keySet());
  }

  @Test
  void everyCallsitesKeyIsAKnownCallee() {
    // THE property whose absence forced findCallSiteLine to do a name-based join.
    // `callsites` is NOT project-filtered (it holds library targets too), so the check is:
    // every PROJECT key of callsites[caller] must appear in callees[caller].
    for (var caller : result.callsites().entrySet()) {
      List<String> callees = result.graph().getOrDefault(caller.getKey(), List.of());
      for (String target : caller.getValue().keySet()) {
        if (!target.startsWith("<com.example.app.")) continue; // library target: not in `callees`
        if (caller.getValue().get(target).stream()
            .allMatch(ref -> Boolean.TRUE.equals(ref.declaredOnly()))) continue;
        assertTrue(
            callees.contains(target),
            "callsites key not present in callees: "
                + target
                + " (caller "
                + caller.getKey()
                + ")");
      }
    }
  }

  @Test
  void callSiteListsAreSortedByLineThenStmtIdAndNonEmpty() {
    // Sorted by (line, stmtId), NOT by stmtId string. Sorting by the id was a lexicographic sort
    // in which "#s10" precedes "#s3", so the list was in NO meaningful order and its first entry
    // was not the lowest line -- which is how first_line shipped 14,039 wrong line numbers
    // (66c49d7). This fixture demonstrates it directly: #s10 is at line 10, #s3 at line 7.
    //
    // Both keys are nullable, hence nullsLast: an unreachable statement has no id, a synthetic
    // one has no line.
    //
    // The order is for READABILITY. No consumer may depend on it for meaning -- that dependency
    // is what broke. See buildIsDeterministic / keyOrderIsDeterministic for the byte-identical
    // guarantee.
    Comparator<CallGraphBuilder.CallSiteRef> expected =
        Comparator.comparing(
                CallGraphBuilder.CallSiteRef::line, Comparator.nullsLast(Comparator.naturalOrder()))
            .thenComparing(
                CallGraphBuilder.CallSiteRef::stmtId,
                Comparator.nullsLast(Comparator.naturalOrder()));
    for (var caller : result.callsites().entrySet()) {
      for (var e : caller.getValue().entrySet()) {
        List<CallGraphBuilder.CallSiteRef> sites = e.getValue();
        assertFalse(sites.isEmpty(), "empty call-site list for " + e.getKey());
        List<CallGraphBuilder.CallSiteRef> sorted = sites.stream().sorted(expected).toList();
        assertEquals(
            sorted, sites, "call-site list must be sorted by (line, stmtId): " + e.getKey());
      }
    }
  }

  @Test
  void anAbsentLineIsNullNotZeroAndAnAbsentStmtIdIsNullNotEmptyString() {
    // The CONTRACT: absence is null (an omitted JSON key), never the sentinels 0 and "". A
    // sentinel that reads as a valid value is the same class of lie the (callee, line) identity
    // was -- "has no stmtId" and "is unreachable" are meant to be the same fact.
    //
    // UnreachableCallSiteFixture DOES contribute id-less call sites (see
    // aCallSiteInUnreachableCodeHasNoStmtIdButKeepsItsLine); this asserts they arrive as NULL,
    // not as "".
    for (var caller : result.callsites().entrySet()) {
      for (var e : caller.getValue().entrySet()) {
        for (CallGraphBuilder.CallSiteRef ref : e.getValue()) {
          assertNotEquals("", ref.stmtId(), "an absent stmtId must be null, never \"\"");
          assertNotEquals(Integer.valueOf(0), ref.line(), "an absent line must be null, never 0");
        }
      }
    }
  }

  @Test
  void aCalleeCalledTwiceRecordsBothLines() {
    // NestedExceptionService.nestedHandle calls PrintStream.println at two distinct lines.
    String caller = "<com.example.app.NestedExceptionService: void nestedHandle(int)>";
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = result.callsites().get(caller);
    assertNotNull(sites, "fixture caller must have call sites: " + caller);
    List<CallGraphBuilder.CallSiteRef> printlnSites =
        sites.entrySet().stream()
            .filter(e -> e.getKey().contains("PrintStream") && e.getKey().contains("println"))
            .map(Map.Entry::getValue)
            .findFirst()
            .orElseThrow(() -> new AssertionError("no println call site recorded"));
    assertTrue(
        printlnSites.size() >= 2,
        "println is called from >1 line; both must be recorded, got " + printlnSites);
  }

  @Test
  void buildIsDeterministic() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BytecodeTracer t2 = new BytecodeTracer(cp, List.of("com.example.app"), null);
    CallGraphBuilder.CallGraphResult second = new CallGraphBuilder(t2).buildCallGraph();
    assertEquals(result.callsites(), second.callsites(), "callsites content must be reproducible");
    assertEquals(result.graph(), second.graph(), "callees content must be reproducible");
  }

  @Test
  void keyOrderIsDeterministic() {
    // Ensures byte-identical output: top-level keys and inner callsites keys must be in
    // sorted order.
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BytecodeTracer t2 = new BytecodeTracer(cp, List.of("com.example.app"), null);
    CallGraphBuilder.CallGraphResult second = new CallGraphBuilder(t2).buildCallGraph();

    // Check graph key order.
    List<String> firstGraphKeys = List.copyOf(result.graph().keySet());
    List<String> secondGraphKeys = List.copyOf(second.graph().keySet());
    assertEquals(
        firstGraphKeys,
        secondGraphKeys,
        "graph keys must be in identical order across runs for byte-determinism");

    // Check callsites outer key order.
    List<String> firstCallsitesKeys = List.copyOf(result.callsites().keySet());
    List<String> secondCallsitesKeys = List.copyOf(second.callsites().keySet());
    assertEquals(
        firstCallsitesKeys,
        secondCallsitesKeys,
        "callsites outer keys must be in identical order across runs");

    // Check callsites inner key order for each caller.
    for (String caller : firstCallsitesKeys) {
      Map<String, List<CallGraphBuilder.CallSiteRef>> first = result.callsites().get(caller);
      Map<String, List<CallGraphBuilder.CallSiteRef>> second_inner = second.callsites().get(caller);
      List<String> firstInnerKeys = List.copyOf(first.keySet());
      List<String> secondInnerKeys = List.copyOf(second_inner.keySet());
      assertEquals(
          firstInnerKeys,
          secondInnerKeys,
          "callsites inner keys for " + caller + " must be in identical order");
    }

    // Check methodLines key order.
    List<String> firstMethodKeys = List.copyOf(result.methodLines().keySet());
    List<String> secondMethodKeys = List.copyOf(second.methodLines().keySet());
    assertEquals(
        firstMethodKeys,
        secondMethodKeys,
        "methodLines keys must be in identical order across runs for byte-determinism");
  }

  @Test
  void twoInvokesOfTheSameCalleeOnOneLineAreTwoCallSites() {
    String caller =
        "<com.example.app.CallSiteFixture: java.lang.String"
            + " sameLineTwice(java.lang.String,java.lang.String)>";
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites = result.callsites().get(caller);
    assertNotNull(sites, "fixture caller must have call sites");
    List<CallGraphBuilder.CallSiteRef> trims =
        sites.entrySet().stream()
            .filter(e -> e.getKey().contains("CallSiteFixture") && e.getKey().contains("trim"))
            .map(Map.Entry::getValue)
            .findFirst()
            .orElseThrow(() -> new AssertionError("no trim() call site recorded"));
    assertEquals(2, trims.size(), "two invokes on one line are TWO call sites, got " + trims);
    assertEquals(
        2,
        trims.stream().map(CallGraphBuilder.CallSiteRef::stmtId).distinct().count(),
        "the two call sites must have DISTINCT stmt ids");
    assertEquals(
        1,
        trims.stream().map(CallGraphBuilder.CallSiteRef::line).distinct().count(),
        "...but the SAME line -- which is exactly why line was the wrong identity");
  }

  private static final String UNREACHABLE_CALLER =
      "<com.example.app.UnreachableCallSiteFixture: void relocalizeLike()>";

  @Test
  void everyReachableCallSiteCarriesAStmtId() {
    // Every call site OUTSIDE the deliberately-unreachable fixture method is in a block, so it
    // has an id. This used to assert it of EVERY call site, on the grounds that "the fixture has
    // no unreachable code" -- an acknowledged, documented hole: the branch appeared only on real
    // corpora (8 call sites on jdtcore, all in Main.relocalize). It is now a fixture.
    for (var caller : result.callsites().entrySet()) {
      if (caller.getKey().equals(UNREACHABLE_CALLER)) continue;
      for (var e : caller.getValue().entrySet())
        for (CallGraphBuilder.CallSiteRef ref : e.getValue())
          assertNotNull(
              ref.stmtId(),
              "reachable call site has no stmt id: " + caller.getKey() + " -> " + e.getKey());
    }
  }

  @Test
  void aCallSiteInUnreachableCodeHasNoStmtIdButKeepsItsLine() {
    // The catch-and-rethrow in UnreachableCallSiteFixture.relocalizeLike: SootUp's linearised
    // statement list is a SUPERSET of its reachable block graph, so the handler's statements
    // exist but belong to NO block. No block => no id => nowhere to hang a drilldown edge.
    //
    // "Has no stmtId" and "is unreachable" are THE SAME FACT -- which is exactly why the id must
    // be null and not the sentinel "". The LINE is independent and is still real.
    Map<String, List<CallGraphBuilder.CallSiteRef>> sites =
        result.callsites().get(UNREACHABLE_CALLER);
    assertNotNull(sites, "fixture method must have call sites: " + UNREACHABLE_CALLER);

    List<CallGraphBuilder.CallSiteRef> idless =
        sites.values().stream().flatMap(List::stream).filter(r -> r.stmtId() == null).toList();

    assertTrue(
        idless.size() >= 2,
        "the catch handler's calls are in no block, so they must have no stmtId; got " + idless);
    assertTrue(
        idless.stream().allMatch(r -> r.line() != null && r.line() > 0),
        "an unreachable call site still carries a REAL line -- line and stmtId are independent: "
            + idless);

    // ...and the try body's calls ARE reachable, so they DO have ids. Both cases in one method.
    assertTrue(
        sites.values().stream().flatMap(List::stream).anyMatch(r -> r.stmtId() != null),
        "the try body's calls are reachable and must carry stmt ids");
  }
}
