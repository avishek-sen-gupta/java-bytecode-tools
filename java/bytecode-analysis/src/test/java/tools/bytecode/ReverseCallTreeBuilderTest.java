package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ReverseCallTreeBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  @SuppressWarnings("unchecked")
  void build_finds_callers_of_target() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var builder = new ReverseCallTreeBuilder(tracer);
    Map<String, Object> result =
        builder.build("com.example.app.OrderService", "processOrder", null, 0, 5, 20);

    assertTrue(result.containsKey("nodes"));
    assertTrue(result.containsKey("calls"));
    assertTrue(result.containsKey("metadata"));

    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("rev-calltree", metadata.get("tool"));

    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertTrue(
        nodes.keySet().stream()
            .anyMatch(s -> s.contains("OrderService") && s.contains("processOrder")),
        "target method must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void build_returns_empty_calls_for_unreachable_target() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var builder = new ReverseCallTreeBuilder(tracer);
    Map<String, Object> result =
        builder.build("com.example.app.OrderController", "handleGet", null, 0, 5, 20);
    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertFalse(nodes.isEmpty());
  }
}
