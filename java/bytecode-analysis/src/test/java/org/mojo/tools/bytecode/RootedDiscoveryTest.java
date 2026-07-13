package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class RootedDiscoveryTest {

  private static final String CONTROLLER =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";
  private static final String SERVICE =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  private CalleeClassifier classifier() {
    return new CalleeClassifier(tracer.getView(), List.of("com.example.app"));
  }

  private SootMethod method(String sig) {
    Optional<SootMethod> m = classifier().resolve(sig);
    assertTrue(m.isPresent(), "fixture method must resolve: " + sig);
    return m.get();
  }

  /** A callee provider backed by fixed (signature, line) pairs. */
  private Function<String, List<ForwardTracer.CallSite>> siteProviderOf(
      Map<String, List<ForwardTracer.CallSite>> edges) {
    return sig -> edges.getOrDefault(sig, List.of());
  }

  /** Build a single-site provider for a simple caller -> [callees] map, each at line 1. */
  private Function<String, List<ForwardTracer.CallSite>> providerOf(
      Map<String, List<String>> edges) {
    Map<String, List<ForwardTracer.CallSite>> sites = new LinkedHashMap<>();
    edges.forEach(
        (caller, callees) ->
            sites.put(
                caller,
                callees.stream()
                    .map(callee -> new ForwardTracer.CallSite(callee, 1, ""))
                    .toList()));
    return siteProviderOf(sites);
  }

  @Test
  void rootWithNoCalleesYieldsJustTheRoot() {
    RootedDiscovery d = new RootedDiscovery(classifier(), providerOf(Map.of()));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));
    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    assertEquals(java.util.Set.of(SERVICE), found.sigToMethod().keySet());
  }

  @Test
  void reachableCalleeIsDiscoveredAndClassifiedNormal() {
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(CONTROLLER, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    assertTrue(found.discovery().normalMethods().contains(SERVICE));
    assertTrue(found.sigToMethod().containsKey(SERVICE), "callee must carry its SootMethod");
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL, 1, "")),
        found.discovery().calleeMap().get(CONTROLLER));
  }

  @Test
  void outOfProjectCalleeIsFilteredAndNotFollowed() {
    String lib = "<java.lang.String: java.lang.String toUpperCase()>";
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(SERVICE, List.of(lib))));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));

    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(lib, Classification.FILTERED, 1, "")),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void selfRecursionTerminatesAndAppearsOnce() {
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(SERVICE, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(SERVICE, method(SERVICE));

    assertEquals(java.util.Set.of(SERVICE), found.discovery().normalMethods());
    // The back-edge is a plain ref, NOT a cycle -- see the CYCLE constraint in the plan header.
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL, 1, "")),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void mutualRecursionTerminatesWithBothAsNormal() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            providerOf(Map.of(CONTROLLER, List.of(SERVICE), SERVICE, List.of(CONTROLLER))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    assertEquals(java.util.Set.of(CONTROLLER, SERVICE), found.discovery().normalMethods());
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(CONTROLLER, Classification.NORMAL, 1, "")),
        found.discovery().calleeMap().get(SERVICE));
  }

  @Test
  void neverEmitsCycleClassification() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            providerOf(Map.of(CONTROLLER, List.of(SERVICE), SERVICE, List.of(CONTROLLER))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    boolean anyCycle =
        found.discovery().calleeMap().values().stream()
            .flatMap(List::stream)
            .anyMatch(e -> e.classification() == Classification.CYCLE);
    assertFalse(
        anyCycle, "CYCLE must never be produced -- it would break rooted/whole equivalence");
  }

  private static final String HANDLE_CHECK =
      "<com.example.app.OrderController: java.lang.String handleCheck(int)>";
  private static final String ORDER_EXISTS =
      "<com.example.app.OrderService: boolean orderExists(int)>";

  /**
   * Diamond: root ({@code handleGet}) calls both A ({@code handleCheck}) and B ({@code
   * processOrder}); both A and B call the same shared descendant C ({@code orderExists}). This is
   * the one shape where push-before-visited DFS behaviour could theoretically double-discover or
   * double-count a node reached via two independent parents.
   */
  @Test
  void diamondSharedDescendantIsDiscoveredOnceViaBothParents() {
    String root = CONTROLLER; // handleGet
    String a = HANDLE_CHECK;
    String b = SERVICE; // processOrder
    String c = ORDER_EXISTS;

    RootedDiscovery d =
        new RootedDiscovery(
            classifier(), providerOf(Map.of(root, List.of(a, b), a, List.of(c), b, List.of(c))));
    RootedDiscovery.Discovered found = d.discoverFrom(root, method(root));

    assertEquals(java.util.Set.of(root, a, b, c), found.discovery().normalMethods());
    assertEquals(1, java.util.Collections.frequency(found.sigToMethod().keySet(), c));
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(c, Classification.NORMAL, 1, "")),
        found.discovery().calleeMap().get(a),
        "A must list C as a NORMAL callee");
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(c, Classification.NORMAL, 1, "")),
        found.discovery().calleeMap().get(b),
        "B must list C as a NORMAL callee");
  }

  @Test
  void aCalleeCalledFromTwoLinesYieldsTwoEntries() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            siteProviderOf(
                Map.of(
                    CONTROLLER,
                    List.of(
                        new ForwardTracer.CallSite(SERVICE, 10, ""),
                        new ForwardTracer.CallSite(SERVICE, 20, "")))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    List<DiscoveryResult.CalleeEntry> entries = found.discovery().calleeMap().get(CONTROLLER);
    assertEquals(2, entries.size(), "two call sites must yield two entries");
    assertEquals(
        List.of(10, 20), entries.stream().map(DiscoveryResult.CalleeEntry::callSiteLine).toList());
    // ...but the method itself is discovered ONCE
    assertEquals(java.util.Set.of(CONTROLLER, SERVICE), found.discovery().normalMethods());
    assertEquals(1, found.sigToMethod().keySet().stream().filter(SERVICE::equals).count());
  }

  @Test
  void calleeEntryCarriesTheLine() {
    RootedDiscovery d =
        new RootedDiscovery(
            classifier(),
            siteProviderOf(
                Map.of(CONTROLLER, List.of(new ForwardTracer.CallSite(SERVICE, 42, "")))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));
    assertEquals(
        List.of(new DiscoveryResult.CalleeEntry(SERVICE, Classification.NORMAL, 42, "")),
        found.discovery().calleeMap().get(CONTROLLER));
  }

  @Test
  void everyNormalCalleeIsAKeyInTheResult() {
    // The invariant cfg-root relies on: a ref:true child is always present in refIndex.
    RootedDiscovery d =
        new RootedDiscovery(classifier(), providerOf(Map.of(CONTROLLER, List.of(SERVICE))));
    RootedDiscovery.Discovered found = d.discoverFrom(CONTROLLER, method(CONTROLLER));

    found.discovery().calleeMap().values().stream()
        .flatMap(List::stream)
        .filter(e -> e.classification() == Classification.NORMAL)
        .forEach(
            e ->
                assertTrue(
                    found.discovery().normalMethods().contains(e.signature()),
                    "NORMAL callee must be discovered: " + e.signature()));
  }
}
