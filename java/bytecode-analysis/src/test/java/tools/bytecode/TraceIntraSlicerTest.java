package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class TraceIntraSlicerTest {

  private static Map<String, Object> buildEnvelope() {
    Map<String, Object> trace = new LinkedHashMap<>();
    trace.put("class", "com.example.app.OrderService");
    trace.put("method", "processOrder");
    trace.put(
        "blocks",
        List.of(
            Map.of("id", "B0", "stmts", List.of(Map.of("line", 16, "stmtId", "s0"))),
            Map.of("id", "B1", "stmts", List.of(Map.of("line", 20, "stmtId", "s1"))),
            Map.of("id", "B2", "stmts", List.of(Map.of("line", 24, "stmtId", "s2")))));
    trace.put(
        "edges",
        List.of(
            Map.of("fromBlock", "B0", "toBlock", "B1"),
            Map.of("fromBlock", "B1", "toBlock", "B2")));
    trace.put("traps", List.of());
    trace.put("children", List.of());
    Map<String, Object> envelope = new LinkedHashMap<>();
    envelope.put("trace", trace);
    envelope.put("refIndex", new LinkedHashMap<>());
    return envelope;
  }

  @Test
  @SuppressWarnings("unchecked")
  void slice_returns_envelope_with_trace_and_sliceParams() {
    Map<String, Object> envelope = buildEnvelope();

    Map<String, Object> result =
        new TraceIntraSlicer().slice(envelope, "com.example.app.OrderService", 16, 24);

    assertTrue(result.containsKey("trace"));
    assertTrue(result.containsKey("sliceParams"));
    assertTrue(result.containsKey("refIndex"));

    Map<String, Object> sliceParams = (Map<String, Object>) result.get("sliceParams");
    assertEquals(16, sliceParams.get("fromLine"));
    assertEquals(24, sliceParams.get("toLine"));

    Map<String, Object> trace = (Map<String, Object>) result.get("trace");
    assertTrue(trace.containsKey("blocks"), "sliced trace must have blocks");
    List<?> blocks = (List<?>) trace.get("blocks");
    assertFalse(blocks.isEmpty(), "at least one block must survive the slice");
  }
}
