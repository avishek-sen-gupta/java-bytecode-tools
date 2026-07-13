package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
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
  void lineListsAreSortedAndNonEmpty() {
    for (var caller : result.callsites().entrySet()) {
      for (var e : caller.getValue().entrySet()) {
        List<Integer> lines = e.getValue();
        assertFalse(lines.isEmpty(), "empty line list for " + e.getKey());
        List<Integer> sorted = lines.stream().sorted().toList();
        assertEquals(sorted, lines, "line list must be sorted: " + e.getKey());
      }
    }
  }

  @Test
  void aCalleeCalledTwiceRecordsBothLines() {
    // NestedExceptionService.nestedHandle calls PrintStream.println at two distinct lines.
    String caller = "<com.example.app.NestedExceptionService: void nestedHandle(int)>";
    Map<String, List<Integer>> sites = result.callsites().get(caller);
    assertNotNull(sites, "fixture caller must have call sites: " + caller);
    List<Integer> printlnLines =
        sites.entrySet().stream()
            .filter(e -> e.getKey().contains("PrintStream") && e.getKey().contains("println"))
            .map(Map.Entry::getValue)
            .findFirst()
            .orElseThrow(() -> new AssertionError("no println call site recorded"));
    assertTrue(
        printlnLines.size() >= 2,
        "println is called from >1 line; both must be recorded, got " + printlnLines);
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
      Map<String, List<Integer>> first = result.callsites().get(caller);
      Map<String, List<Integer>> second_inner = second.callsites().get(caller);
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
}
