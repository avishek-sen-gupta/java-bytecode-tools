package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.CallTree;

class ForwardCallTreeBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  void build_returns_nodes_calls_and_metadata() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    var builder = new ForwardCallTreeBuilder(tracer);
    CallTree result = builder.build("com.example.app.OrderService", "processOrder", List.of(), 0);

    assertFalse(result.nodes().isEmpty());

    String rootSig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
    assertTrue(result.nodes().containsKey(rootSig), "nodes must contain root sig");

    var rootNode = result.nodes().get(rootSig);
    assertEquals("java_method", rootNode.nodeType());
    assertEquals("com.example.app.OrderService", rootNode.className());
    assertEquals("processOrder", rootNode.method());

    assertFalse(result.calls().isEmpty(), "processOrder must produce at least one call edge");

    assertEquals("calltree", result.metadata().get("tool"));
    assertEquals("com.example.app.OrderService", result.metadata().get("entryClass"));
    assertEquals("processOrder", result.metadata().get("entryMethod"));
  }

  @Test
  void build_respects_max_depth() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    var builder = new ForwardCallTreeBuilder(tracer);
    CallTree depth1 = builder.build("com.example.app.OrderService", "processOrder", List.of(), 1);
    CallTree unlimited =
        builder.build("com.example.app.OrderService", "processOrder", List.of(), 0);

    assertTrue(
        unlimited.nodes().size() >= depth1.nodes().size(),
        "unlimited depth must visit at least as many nodes as depth=1");
  }
}
