package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class TraceInterSlicerTest {

  private static Map<String, Object> buildEnvelope(String rootClass) {
    Map<String, Object> trace = new LinkedHashMap<>();
    trace.put("class", rootClass);
    trace.put("method", "processOrder");
    trace.put("blocks", List.of());
    trace.put("edges", List.of());
    trace.put("traps", List.of());
    trace.put("children", List.of());
    Map<String, Object> envelope = new LinkedHashMap<>();
    envelope.put("trace", trace);
    envelope.put("refIndex", new LinkedHashMap<>());
    return envelope;
  }

  @Test
  @SuppressWarnings("unchecked")
  void slice_extracts_subtree_at_target_class() {
    Map<String, Object> envelope = buildEnvelope("com.example.app.OrderService");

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
