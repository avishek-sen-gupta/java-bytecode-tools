package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.CallTree;

class ReverseCallTreeBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  void build_finds_callers_of_target() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    var builder = new ReverseCallTreeBuilder(tracer);
    CallTree result = builder.build("com.example.app.OrderService", "processOrder", null, 0, 5, 20);

    Map<String, Object> metadata = result.metadata();
    assertEquals("rev-calltree", metadata.get("tool"));

    assertTrue(
        result.nodes().keySet().stream()
            .anyMatch(s -> s.contains("OrderService") && s.contains("processOrder")),
        "target method must be in nodes");
  }

  @Test
  void build_returns_empty_calls_when_no_callers_found() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    var builder = new ReverseCallTreeBuilder(tracer);
    CallTree result = builder.build("com.example.app.OrderController", "handleGet", null, 0, 5, 20);
    assertTrue(result.calls().isEmpty(), "calls must be empty when target has no callers");
    assertFalse(result.nodes().isEmpty(), "nodes must contain at least the target method");
  }
}
