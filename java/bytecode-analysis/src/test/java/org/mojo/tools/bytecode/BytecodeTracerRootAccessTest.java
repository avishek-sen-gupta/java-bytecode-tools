package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class BytecodeTracerRootAccessTest {

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  @Test
  void exposesProjectPrefixes() {
    assertEquals(List.of("com.example.app"), tracer.getProjectPrefixes());
  }

  @Test
  void resolvesRootMethodByName() {
    SootMethod m = tracer.resolveMethodByName("com.example.app.OrderService", "processOrder");
    assertEquals(
        "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        m.getSignature().toString());
  }

  @Test
  void unknownClassThrows() {
    RuntimeException e =
        assertThrows(
            RuntimeException.class,
            () -> tracer.resolveMethodByName("com.example.app.Nope", "whatever"));
    assertTrue(e.getMessage().contains("Class not found"), e.getMessage());
  }

  @Test
  void unknownMethodThrows() {
    RuntimeException e =
        assertThrows(
            RuntimeException.class,
            () -> tracer.resolveMethodByName("com.example.app.OrderService", "nope"));
    assertTrue(e.getMessage().contains("No method named"), e.getMessage());
  }
}
