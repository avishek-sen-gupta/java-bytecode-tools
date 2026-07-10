package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;

class BytecodeTracerComputeCalleesTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Test
  void computeCallees_returns_callees_of_processOrder() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    String sig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
    List<String> callees = tracer.computeCallees(sig);
    assertFalse(callees.isEmpty(), "processOrder must call at least one other method");
    // processOrder calls repo.findById, repo.save, and transform
    assertTrue(
        callees.stream().anyMatch(s -> s.contains("findById")),
        "expected a callee containing findById, got: " + callees);
    // processOrder calls: repo.findById, repo.save, transform (plus possibly java.lang.Object init
    // etc.)
    assertTrue(
        callees.size() >= 3,
        "processOrder must produce at least 3 callee entries (findById, save, transform), got: "
            + callees);
    assertTrue(
        callees.stream().anyMatch(s -> s.contains("save")),
        "expected a callee containing save, got: " + callees);
  }

  @Test
  void computeCallees_returns_empty_for_unknown_sig() {
    var tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
    List<String> callees = tracer.computeCallees("<com.example.app.NoSuch: void missing()>");
    assertEquals(List.of(), callees);
  }
}
