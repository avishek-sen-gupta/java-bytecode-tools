package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ForwardTracerNoCgTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  @SuppressWarnings("unchecked")
  void traceForward_works_without_call_graph_file() throws Exception {
    // BytecodeTracer with null callGraphCache — no pre-built call graph
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var ft = new ForwardTracer(tracer);
    Map<String, Object> result =
        ft.traceForward("com.example.app.OrderService", "processOrder", null);
    assertNotNull(result, "trace must not be null");
    assertTrue(result.containsKey("blocks"), "root node must have blocks");
    List<?> children = (List<?>) result.getOrDefault("children", List.of());
    assertFalse(children.isEmpty(), "processOrder must have at least one child call");
  }
}
