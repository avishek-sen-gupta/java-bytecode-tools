package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * Seeding CHA from MANY roots, where a root may be a class FQCN standing for every method it
 * declares.
 *
 * <p>The single-root case is covered by {@link CallGraphBuilderRootedTest}; what matters here is
 * that a list of specs resolves to the right entry points, that a spec matching nothing is
 * survivable while a list matching nothing is not, and that {@code seededFrom} reports the RESOLVED
 * signatures rather than the specs — consumers test membership against a method signature verbatim.
 */
class CallGraphBuilderSeededTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String CONTROLLER = "com.example.app.OrderController";
  private static final String HANDLE_GET =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";
  private static final String PROCESS_ORDER =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  private static CallGraphBuilder builder() {
    return new CallGraphBuilder(new BytecodeTracer(CP, List.of("com.example.app"), null));
  }

  private static Set<String> reachable(Map<String, List<String>> graph, Iterable<String> from) {
    Set<String> seen = new HashSet<>();
    Deque<String> stack = new ArrayDeque<>();
    from.forEach(stack::push);
    while (!stack.isEmpty()) {
      String m = stack.pop();
      if (!seen.add(m)) continue;
      graph.getOrDefault(m, List.of()).forEach(stack::push);
    }
    return seen;
  }

  @Test
  void aClassSpecSeedsEveryMethodThatClassDeclares() {
    var result = builder().buildCallGraph(List.of(CONTROLLER));

    assertFalse(result.seededFrom().isEmpty(), "a class spec must resolve to entry points");
    assertTrue(
        result.seededFrom().stream().allMatch(s -> s.startsWith("<" + CONTROLLER + ":")),
        "every seed comes from the named class: " + result.seededFrom());
    assertTrue(
        result.seededFrom().contains(HANDLE_GET),
        "handleGet is declared by the class and has a body: " + result.seededFrom());
    assertTrue(
        result
            .seededFrom()
            .contains("<" + CONTROLLER + ": void <init>(com.example.app.OrderService)>"),
        "the constructor is a method with a body too: " + result.seededFrom());
  }

  @Test
  void seedingFromTheClassReachesWhatItsMethodsReach() {
    var result = builder().buildCallGraph(List.of(CONTROLLER));
    assertTrue(
        reachable(result.graph(), result.seededFrom()).contains(PROCESS_ORDER),
        "handleGet calls OrderService.processOrder, so the class seed must reach it");
  }

  @Test
  void aSignatureSpecAndItsOwnClassSpecDeduplicate() {
    var viaClass = builder().buildCallGraph(List.of(CONTROLLER));
    var viaBoth = builder().buildCallGraph(List.of(HANDLE_GET, CONTROLLER));

    assertEquals(
        viaClass.seededFrom(),
        viaBoth.seededFrom(),
        "naming a method and then its class must not seed that method twice");
  }

  @Test
  void manySpecsSeedTheUnionOfWhatEachResolvesTo() {
    var result = builder().buildCallGraph(List.of(HANDLE_GET, PROCESS_ORDER));
    assertEquals(
        List.of(HANDLE_GET, PROCESS_ORDER).stream().sorted().toList(), result.seededFrom());
  }

  @Test
  void aSpecThatMatchesNothingIsSurvivableWhenAnotherMatches() {
    var result = builder().buildCallGraph(List.of("com.example.NoSuchClass", HANDLE_GET));
    assertEquals(
        List.of(HANDLE_GET),
        result.seededFrom(),
        "an unmatched spec is a warning: a generated seed list will contain interface-only"
            + " classes");
  }

  @Test
  void aSpecListThatMatchesNothingFails() {
    var e =
        assertThrows(
            IllegalArgumentException.class,
            () -> builder().buildCallGraph(List.of("com.example.NoSuchClass", "com.example.Other")),
            "a graph seeded from nothing would answer nothing");
    assertTrue(e.getMessage().contains("no root matched"), e.getMessage());
  }

  @Test
  void anEmptySpecListIsWholeProgram() {
    assertTrue(
        builder().buildCallGraph(List.of()).seededFrom().isEmpty(),
        "absent seededFrom is how a consumer recognises a whole-program graph");
  }

  @Test
  void theSingleRootStringOverloadStillMeansWholeProgramWhenEmpty() {
    assertTrue(builder().buildCallGraph("").seededFrom().isEmpty());
  }

  @Test
  void methodLineScopeCoversTheSeedsThemselves() {
    var result = builder().buildCallGraph(List.of(CONTROLLER));
    assertTrue(
        result.graph().containsKey(HANDLE_GET) || result.callsites().containsKey(HANDLE_GET),
        "a seed must appear in the graph it seeded, not just in seededFrom");
  }
}
