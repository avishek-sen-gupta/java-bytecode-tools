package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Optional;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

class CalleeClassifierTest {

  private static final String PROCESS_ORDER =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";
  private static final String LIBRARY_CALL = "<java.lang.String: java.lang.String toUpperCase()>";
  private static final String NO_SUCH_CLASS = "<com.example.app.DoesNotExist: void gone()>";
  private static final String NO_SUCH_METHOD =
      "<com.example.app.OrderService: void notARealMethod()>";

  private static BytecodeTracer tracer;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    tracer = new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  private CalleeClassifier classifier() {
    return new CalleeClassifier(tracer.getView(), List.of("com.example.app"));
  }

  @Test
  void inProjectMethodWithBodyIsNormal() {
    assertEquals(Classification.NORMAL, classifier().classify(PROCESS_ORDER));
  }

  @Test
  void inProjectMethodResolvesToItsSootMethod() {
    Optional<SootMethod> m = classifier().resolve(PROCESS_ORDER);
    assertTrue(m.isPresent(), "processOrder must resolve");
    assertEquals(PROCESS_ORDER, m.get().getSignature().toString());
  }

  @Test
  void outsidePrefixIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(LIBRARY_CALL));
    assertTrue(classifier().resolve(LIBRARY_CALL).isEmpty());
  }

  @Test
  void unresolvableClassIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(NO_SUCH_CLASS));
  }

  @Test
  void unresolvableMethodIsFiltered() {
    assertEquals(Classification.FILTERED, classifier().classify(NO_SUCH_METHOD));
  }

  @Test
  void malformedSignatureIsFilteredNotThrown() {
    assertEquals(Classification.FILTERED, classifier().classify("not a signature"));
    assertEquals(Classification.FILTERED, classifier().classify(""));
  }

  @Test
  void emptyPrefixListTreatsEverythingResolvableAsInProject() {
    // cfg-root's rooted discovery with no --prefix indexes every class reachable from the root,
    // so the classifier must agree: no prefix means no prefix filter.
    CalleeClassifier noPrefix = new CalleeClassifier(tracer.getView(), List.of());
    assertEquals(Classification.NORMAL, noPrefix.classify(PROCESS_ORDER));
  }
}
