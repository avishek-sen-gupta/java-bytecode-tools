package org.mojo.tools.sourcecfg.graph;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.mojo.tools.sourcecfg.cfg.NodeKind;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class ProgramGraphBuilderTest {
  private ProgramFixture fixture;

  @BeforeAll
  void compile() {
    fixture = new ProgramFixture("program");
  }

  private Set<String> edges(ProgramGraph graph, EdgeKind kind) {
    return graph.edges().stream()
        .filter(e -> e.kind() == kind)
        .map(e -> e.from() + " -> " + e.to())
        .collect(Collectors.toSet());
  }

  @Test
  void stitchesReachableMethodsBreadthFirstWithSharedOpaqueCallees() {
    ProgramGraph graph = fixture.graph("demo.App#total");

    assertEquals("<demo.App: double total(demo.Shape)>", graph.root());
    assertEquals(
        List.of(
            "m0:n0 <demo.App: double total(demo.Shape)>",
            "m1:n0 <demo.Circle: double area()>",
            "m2:n0 <demo.Square: double area()>",
            "m3:n0 <demo.Square: double side()>"),
        graph.nodes().stream()
            .filter(n -> n.cfg().kind() == NodeKind.ENTRY)
            .map(n -> n.id() + " " + n.method())
            .toList());
    assertEquals(
        List.of("o0 <java.lang.Math: int abs(int)>"),
        graph.nodes().stream()
            .filter(n -> n.cfg().kind() == NodeKind.OPAQUE)
            .map(n -> n.id() + " " + n.method())
            .toList());
    assertEquals(
        Set.of("m0:n2 -> m1:n0", "m0:n2 -> m2:n0", "m0:n2 -> o0", "m2:n2 -> m3:n0"),
        edges(graph, EdgeKind.CALL));
    assertEquals(
        Set.of("m1:n1 -> m0:n2", "m2:n1 -> m0:n2", "m3:n1 -> m2:n2"),
        edges(graph, EdgeKind.RETURN));
    assertEquals(
        Set.of("m0:n0 -> m0:n2", "m0:n2 -> m0:n1"),
        edges(graph, EdgeKind.FLOW).stream()
            .filter(e -> e.startsWith("m0:"))
            .collect(Collectors.toSet()));
  }

  @Test
  void recursionTerminates() {
    ProgramGraph graph = fixture.graph("demo.App#fact");

    assertEquals(Set.of("m0:n2 -> m0:n0"), edges(graph, EdgeKind.CALL));
    assertEquals(Set.of("m0:n1 -> m0:n2"), edges(graph, EdgeKind.RETURN));
    assertEquals(1, graph.nodes().stream().filter(n -> n.cfg().kind() == NodeKind.ENTRY).count());
  }

  @Test
  void outputIsDeterministic() {
    GraphJsonWriter writer = new GraphJsonWriter(new com.fasterxml.jackson.databind.ObjectMapper());

    assertEquals(
        writer.toJson(fixture.graph("demo.App#total")),
        writer.toJson(new ProgramFixture("program").graph("demo.App#total")));
  }
}
