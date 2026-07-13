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

  @Test
  void everyCallsitesKeyIsAKnownCallee() {
    // THE property whose absence forced findCallSiteLine to do a name-based join.
    // `callsites` is NOT project-filtered (it holds library targets too), so the check is:
    // every PROJECT key of callsites[caller] must appear in callees[caller].
    for (var caller : result.callsites().entrySet()) {
      List<String> callees = result.graph().getOrDefault(caller.getKey(), List.of());
      for (String target : caller.getValue().keySet()) {
        if (!target.startsWith("<com.example.app.")) continue; // library target: not in `callees`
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
  void callSiteListsAreSortedByStmtIdAndNonEmpty() {
    // Determinism now comes from sorting by stmtId (then line), NOT from a TreeSet<Integer> of
    // lines -- that old sort key is exactly what collapsed two distinct call sites sharing a
    // line into one. See buildIsDeterministic / keyOrderIsDeterministic for the byte-identical
    // guarantee this replaces.
    for (var caller : result.callsites().entrySet()) {
      for (var e : caller.getValue().entrySet()) {
        List<CallGraphBuilder.CallSiteRef> sites = e.getValue();
        assertFalse(sites.isEmpty(), "empty call-site list for " + e.getKey());
        List<CallGraphBuilder.CallSiteRef> sorted =
            sites.stream()
                .sorted(
                    Comparator.comparing(CallGraphBuilder.CallSiteRef::stmtId)
                        .thenComparingInt(CallGraphBuilder.CallSiteRef::line))
                .toList();
        assertEquals(
            sorted, sites, "call-site list must be sorted by (stmtId, line): " + e.getKey());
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

  @Test
  void everyFixtureCallSiteCarriesAStmtId() {
    // The fixture has no unreachable code, so EVERY call site must have an id. (On a real corpus
    // a handful do not -- those are statements in unreachable code, which belong to no block.)
    for (var caller : result.callsites().entrySet())
      for (var e : caller.getValue().entrySet())
        for (CallGraphBuilder.CallSiteRef ref : e.getValue())
          assertFalse(
              ref.stmtId().isEmpty(),
              "fixture call site has no stmt id: " + caller.getKey() + " -> " + e.getKey());
  }
}
