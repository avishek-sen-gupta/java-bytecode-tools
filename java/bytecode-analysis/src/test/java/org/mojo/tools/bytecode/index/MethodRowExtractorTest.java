package org.mojo.tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.model.SootClass;
import sootup.core.model.SootMethod;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class MethodRowExtractorTest {

  static JavaView view;
  static SootMethod processOrder;
  static Set<String> appClassNames;

  @BeforeAll
  static void loadFixtures() {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    AnalysisInputLocation loc = new JavaClassPathAnalysisInputLocation(fixtures);
    view = new JavaView(List.of(loc));
    appClassNames =
        view.getClasses().map(c -> c.getType().getFullyQualifiedName()).collect(Collectors.toSet());
    SootClass orderService =
        view.getClasses()
            .filter(c -> c.getType().getFullyQualifiedName().equals("com.example.app.OrderService"))
            .findFirst()
            .orElseThrow();
    processOrder =
        orderService.getMethods().stream()
            .filter(m -> m.getName().equals("processOrder"))
            .findFirst()
            .orElseThrow();
  }

  @Test
  void methodRowHasCorrectSignature() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<String> row = ex.methodRow(processOrder);
    assertEquals(processOrder.getSignature().toString(), row.get(1)); // method_sig
  }

  @Test
  void methodRowHasCorrectClassName() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<String> row = ex.methodRow(processOrder);
    assertEquals("com.example.app.OrderService", row.get(2)); // class_name
  }

  @Test
  void methodRowScopeIsApp() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<String> row = ex.methodRow(processOrder);
    assertEquals("app", row.get(9)); // scope
  }

  @Test
  void methodRowHasUuidId() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<String> row = ex.methodRow(processOrder);
    assertTrue(row.get(0).matches("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"));
  }

  @Test
  void methodRowHasTenColumns() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<String> row = ex.methodRow(processOrder);
    assertEquals(10, row.size());
  }

  @Test
  void paramRowsHaveCorrectPositions() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<List<String>> rows = ex.methodParamRows(processOrder);
    // processOrder(int id) has one param at position 0
    assertEquals(1, rows.size());
    assertEquals("0", rows.get(0).get(2)); // position
    assertEquals("int", rows.get(0).get(3)); // param_type
  }

  @Test
  void annotationRowsEmptyWhenNoAnnotations() {
    MethodRowExtractor ex = new MethodRowExtractor(appClassNames);
    List<List<String>> rows = ex.methodAnnotationRows(processOrder);
    assertEquals(0, rows.size());
  }
}
