package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ForwardCallTreeBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  @SuppressWarnings("unchecked")
  void build_returns_nodes_calls_and_metadata() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var builder = new ForwardCallTreeBuilder(tracer);
    Map<String, Object> result =
        builder.build("com.example.app.OrderService", "processOrder", List.of(), 0);

    assertTrue(result.containsKey("nodes"));
    assertTrue(result.containsKey("calls"));
    assertTrue(result.containsKey("metadata"));

    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertFalse(nodes.isEmpty());

    String rootSig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
    assertTrue(nodes.containsKey(rootSig), "nodes must contain root sig");

    Map<String, Object> rootNode = (Map<String, Object>) nodes.get(rootSig);
    assertEquals("java_method", rootNode.get("node_type"));
    assertEquals("com.example.app.OrderService", rootNode.get("class"));
    assertEquals("processOrder", rootNode.get("method"));

    List<Map<String, Object>> calls = (List<Map<String, Object>>) result.get("calls");
    assertFalse(calls.isEmpty(), "processOrder must produce at least one call edge");

    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("calltree", metadata.get("tool"));
    assertEquals("com.example.app.OrderService", metadata.get("entryClass"));
    assertEquals("processOrder", metadata.get("entryMethod"));
  }

  @Test
  @SuppressWarnings("unchecked")
  void build_respects_max_depth() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var builder = new ForwardCallTreeBuilder(tracer);
    Map<String, Object> depth1 =
        builder.build("com.example.app.OrderService", "processOrder", List.of(), 1);
    Map<String, Object> unlimited =
        builder.build("com.example.app.OrderService", "processOrder", List.of(), 0);

    Map<String, Object> d1Nodes = (Map<String, Object>) depth1.get("nodes");
    Map<String, Object> ulNodes = (Map<String, Object>) unlimited.get("nodes");
    assertTrue(
        ulNodes.size() >= d1Nodes.size(),
        "unlimited depth must visit at least as many nodes as depth=1");
  }
}
