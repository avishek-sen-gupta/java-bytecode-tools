package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.Map;
import org.junit.jupiter.api.Test;

class TraceInterSlicerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  @SuppressWarnings("unchecked")
  void slice_extracts_subtree_at_target_class() throws Exception {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var ft = new ForwardTracer(tracer);
    var artifacts = ft.traceForwardArtifacts("com.example.app.OrderService", "processOrder", null);
    // artifacts.cfg() is already {"trace": ..., "refIndex": {...}}
    Map<String, Object> envelope = artifacts.cfg();

    Map<String, Object> result =
        new TraceInterSlicer().slice(envelope, "com.example.app.OrderService", 0);

    assertTrue(result.containsKey("trace"), "result must have trace");
    assertTrue(result.containsKey("refIndex"), "result must have refIndex");
    Map<String, Object> trace = (Map<String, Object>) result.get("trace");
    assertTrue(trace.containsKey("class"), "trace root must have class");
    String rootClass = (String) trace.get("class");
    assertEquals("com.example.app.OrderService", rootClass);
  }
}
