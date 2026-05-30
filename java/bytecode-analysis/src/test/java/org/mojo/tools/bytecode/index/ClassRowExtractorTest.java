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
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class ClassRowExtractorTest {

  static JavaView view;
  static SootClass orderService;
  static SootClass jdbcOrderRepository;
  static Set<String> appClassNames;

  @BeforeAll
  static void loadFixtures() {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    AnalysisInputLocation loc = new JavaClassPathAnalysisInputLocation(fixtures);
    view = new JavaView(List.of(loc));
    appClassNames =
        view.getClasses().map(c -> c.getType().getFullyQualifiedName()).collect(Collectors.toSet());
    orderService =
        view.getClasses()
            .filter(c -> c.getType().getFullyQualifiedName().equals("com.example.app.OrderService"))
            .findFirst()
            .orElseThrow();
    jdbcOrderRepository =
        view.getClasses()
            .filter(
                c ->
                    c.getType()
                        .getFullyQualifiedName()
                        .equals("com.example.app.JdbcOrderRepository"))
            .findFirst()
            .orElseThrow();
  }

  @Test
  void clazzRowHasCorrectClassName() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<String> row = ex.clazzRow(orderService);
    assertEquals("com.example.app.OrderService", row.get(1)); // index 1 = class_name
  }

  @Test
  void clazzRowScopeIsAppForAppClass() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<String> row = ex.clazzRow(orderService);
    assertEquals("app", row.get(6)); // index 6 = scope
  }

  @Test
  void clazzRowIsNotInterface() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<String> row = ex.clazzRow(orderService);
    assertEquals("false", row.get(3)); // index 3 = is_interface
  }

  @Test
  void clazzRowIdIsUuidFormat() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<String> row = ex.clazzRow(orderService);
    // UUID format: 8-4-4-4-12 hex chars
    assertTrue(row.get(0).matches("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"));
  }

  @Test
  void interfaceRowsEmptyWhenClassImplementsNoInterfaces() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<List<String>> rows = ex.classInterfaceRows(orderService);
    assertEquals(0, rows.size());
  }

  @Test
  void interfaceRowsReturnedForEachInterface() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<List<String>> rows = ex.classInterfaceRows(jdbcOrderRepository);
    assertEquals(1, rows.size());
    List<String> row = rows.get(0);
    assertEquals(3, row.size()); // id, class_name, interface_name
    assertEquals("com.example.app.JdbcOrderRepository", row.get(1));
    assertEquals("com.example.app.OrderRepository", row.get(2));
  }

  @Test
  void annotationRowsEmptyWhenClassHasNoAnnotations() {
    ClassRowExtractor ex = new ClassRowExtractor(appClassNames);
    List<List<String>> rows = ex.classAnnotationRows(orderService);
    assertEquals(0, rows.size());
  }
}
