package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.*;
import org.junit.jupiter.api.Test;

class TraceIntraSlicerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  @SuppressWarnings("unchecked")
  void slice_returns_envelope_with_trace_and_sliceParams() throws Exception {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    var ft = new ForwardTracer(tracer);
    var artifacts = ft.traceForwardArtifacts("com.example.app.OrderService", "processOrder", null);
    // artifacts.cfg() is already {"trace": ..., "refIndex": {...}}
    Map<String, Object> envelope = artifacts.cfg();

    // processOrder spans roughly lines 16-24; slice between 16 and 24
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
