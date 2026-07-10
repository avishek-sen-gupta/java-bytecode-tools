package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.MethodTrace;
import org.mojo.tools.bytecode.output.TracePath;

class BytecodeTracerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  @Test
  void getProjectClasses_includesClassesMatchingEitherOfTwoPrefixes() {
    var multiPrefixTracer =
        new BytecodeTracer(CP, List.of("com.example.app.Order", "com.example.app.Deep"), null);

    List<String> fqcns =
        multiPrefixTracer.getProjectClasses().stream()
            .map(c -> c.getType().getFullyQualifiedName())
            .toList();

    assertTrue(fqcns.contains("com.example.app.OrderService"));
    assertTrue(fqcns.contains("com.example.app.DeepImpl"));
    assertFalse(fqcns.contains("com.example.app.BaseService"));
  }

  @Test
  void getProjectClasses_withSinglePrefix_filtersAsBefore() {
    var singlePrefixTracer = new BytecodeTracer(CP, List.of("com.example.app.Order"), null);

    List<String> fqcns =
        singlePrefixTracer.getProjectClasses().stream()
            .map(c -> c.getType().getFullyQualifiedName())
            .toList();

    assertTrue(fqcns.contains("com.example.app.OrderService"));
    assertFalse(fqcns.contains("com.example.app.DeepImpl"));
  }

  @Test
  void trace_returns_typed_IntraTrace() {
    int toLine = anyLineInProcessOrder();
    IntraTrace result = tracer.trace("com.example.app.OrderService", -1, toLine);
    assertEquals("com.example.app.OrderService", result.className());
    assertEquals(-1, result.fromLine());
    assertEquals(toLine, result.toLine());
    assertFalse(result.traces().isEmpty());
  }

  @Test
  void trace_returns_non_empty_traces_for_valid_method() {
    IntraTrace result = tracer.trace("com.example.app.OrderService", -1, anyLineInProcessOrder());
    assertFalse(result.traces().isEmpty());
    MethodTrace mt = result.traces().get(0);
    assertEquals("processOrder", mt.method());
    assertTrue(mt.methodSignature().contains("processOrder"), "signature must contain method name");
    assertTrue(mt.paths().size() > 0, "paths must be non-empty");
    TracePath path = mt.paths().get(0);
    assertTrue(path.stmtCount() > 0, "stmtCount must be positive");
    assertFalse(path.sourceTrace().isEmpty(), "sourceTrace must not be empty");
    assertFalse(path.stmtDetails().isEmpty(), "stmtDetails must not be empty");
  }

  /** Returns the maximum source line in OrderService.processOrder from bytecode. */
  private static int anyLineInProcessOrder() {
    // Use a concrete known-good line from OrderService — the processOrder method
    // exists in the test fixtures. We use the tracer's view to resolve it.
    sootup.core.types.ClassType ct =
        tracer.getView().getIdentifierFactory().getClassType("com.example.app.OrderService");
    StmtAnalyzer sa = tracer.getStmtAnalyzer();
    return tracer.getView().getClass(ct).orElseThrow().getMethods().stream()
        .filter(m -> m.getName().equals("processOrder"))
        .findFirst()
        .orElseThrow()
        .getBody()
        .getStmtGraph()
        .getNodes()
        .stream()
        .mapToInt(sa::stmtLine)
        .filter(l -> l > 0)
        .max()
        .orElseThrow();
  }
}
