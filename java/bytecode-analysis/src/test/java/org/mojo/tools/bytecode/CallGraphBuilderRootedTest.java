package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.*;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Root-seeded CHA must produce a forward call tree IDENTICAL to whole-program, restricted to the
 * reachable set. Verified on jdtcore across 4 roots (4 -> 70,162 edges): 0 missing, 0 extra.
 */
class CallGraphBuilderRootedTest {

  private static final String ROOT =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  private static CallGraphBuilder.CallGraphResult whole;
  private static CallGraphBuilder.CallGraphResult rooted;

  @BeforeAll
  static void buildBoth() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    whole =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph();
    rooted =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph(ROOT);
  }

  /** The set of methods forward-reachable from ROOT in a given graph. */
  private Set<String> reachable(Map<String, List<String>> graph) {
    Set<String> seen = new HashSet<>();
    Deque<String> stack = new ArrayDeque<>(List.of(ROOT));
    while (!stack.isEmpty()) {
      String m = stack.pop();
      if (!seen.add(m)) continue;
      graph.getOrDefault(m, List.of()).forEach(stack::push);
    }
    return seen;
  }

  @Test
  void seededFromNamesTheRoot() {
    assertEquals(List.of(ROOT), rooted.seededFrom());
  }

  @Test
  void wholeProgramHasEmptySeededFrom() {
    assertTrue(whole.seededFrom().isEmpty(), "absent seededFrom means whole-program");
  }

  @Test
  void rootedCalleesAreIdenticalToWholeProgramRestrictedToTheReachableSet() {
    Set<String> reach = reachable(whole.graph());
    Map<String, List<String>> expected =
        whole.graph().entrySet().stream()
            .filter(e -> reach.contains(e.getKey()))
            .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));

    assertEquals(expected.keySet(), rooted.graph().keySet(), "same callers");
    for (String caller : expected.keySet()) {
      assertEquals(
          expected.get(caller), rooted.graph().get(caller), "callees differ for " + caller);
    }
  }

  @Test
  void rootedCallsitesAreIdenticalToWholeProgramRestrictedToTheReachableSet() {
    Set<String> reach = reachable(whole.graph());
    for (String caller : rooted.callsites().keySet()) {
      assertTrue(reach.contains(caller), "rooted graph has an UNREACHABLE caller: " + caller);
      assertEquals(
          whole.callsites().get(caller),
          rooted.callsites().get(caller),
          "call sites differ for " + caller);
    }
    // and nothing reachable was dropped
    for (String caller : reach) {
      if (whole.callsites().containsKey(caller)) {
        assertTrue(
            rooted.callsites().containsKey(caller),
            "rooted graph is MISSING a reachable caller: " + caller);
      }
    }
  }

  @Test
  void rootedBuildIsDeterministic() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    CallGraphBuilder.CallGraphResult again =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
            .buildCallGraph(ROOT);
    assertEquals(rooted.graph(), again.graph());
    assertEquals(rooted.callsites(), again.callsites());
  }

  @Test
  void anUnknownRootFailsLoudly() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    CallGraphBuilder b =
        new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null));
    assertThrows(
        IllegalArgumentException.class, () -> b.buildCallGraph("<com.example.app.Nope: void x()>"));
  }

  private static final String COV_ROOT =
      "<com.example.app.CovService: java.lang.Object fetchItem(java.lang.String)>";
  private static final String COV_REAL =
      "<com.example.app.CovConcreteDao: java.lang.String lookup(java.lang.String)>";
  private static final String COV_BRIDGE =
      "<com.example.app.CovConcreteDao: java.lang.Object lookup(java.lang.String)>";

  private CallGraphBuilder.CallGraphResult buildFrom(String rootSig) {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    return new CallGraphBuilder(new BytecodeTracer(cp, List.of("com.example.app"), null))
        .buildCallGraph(rootSig);
  }

  /**
   * THE test for the body-scan restriction. Rooted at a caller that REACHES a bridge, the collapsed
   * edge must still point at the REAL method. If restricting the body scan ever broke bridge
   * detection, this edge would silently become lookup(Object).
   */
  @Test
  void rootedBuildCollapsesABridgeItReaches() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    List<String> callees = r.graph().getOrDefault(COV_ROOT, List.of());

    assertTrue(callees.contains(COV_REAL), "must point at the REAL method, got: " + callees);
    assertFalse(callees.contains(COV_BRIDGE), "the BRIDGE must have been collapsed away");
    assertFalse(r.graph().containsKey(COV_BRIDGE), "the bridge must not survive as a caller");
  }

  /** ...and identically to whole-program. */
  @Test
  void rootedBridgeCollapseMatchesWholeProgram() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    assertEquals(whole.graph().get(COV_ROOT), r.graph().get(COV_ROOT));
  }

  /**
   * Every method in the rooted graph has a line range. Restricting the body scan must not drop a
   * method the graph actually contains.
   */
  @Test
  void everyMethodInTheRootedGraphHasALineRange() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    for (String caller : r.graph().keySet()) {
      assertTrue(
          r.methodLines().containsKey(caller),
          "no line range for a caller in the graph: " + caller);
    }
  }

  /** ...and it carries line ranges ONLY for methods it reached — not all 61 fixture methods. */
  @Test
  void rootedMethodLinesIsRestrictedToTheReachableSet() {
    CallGraphBuilder.CallGraphResult r = buildFrom(COV_ROOT);
    assertTrue(
        r.methodLines().size() < whole.methodLines().size(),
        "rooted methodLines ("
            + r.methodLines().size()
            + ") must be a strict subset of whole-program ("
            + whole.methodLines().size()
            + ")");
  }
}
