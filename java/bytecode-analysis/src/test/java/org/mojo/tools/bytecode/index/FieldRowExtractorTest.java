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
import sootup.core.model.SootField;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class FieldRowExtractorTest {

  static JavaView view;
  static SootClass orderService;
  static Set<String> appClassNames;
  static SootField repoField;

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
    repoField =
        orderService.getFields().stream()
            .filter(f -> f.getName().equals("repo"))
            .findFirst()
            .orElseThrow();
  }

  @Test
  void fieldRowHasEightColumns() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals(8, row.size());
  }

  @Test
  void fieldRowHasUuidId() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertTrue(row.get(0).matches("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"));
  }

  @Test
  void fieldRowHasCorrectClassName() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("com.example.app.OrderService", row.get(2)); // class_name at index 2
  }

  @Test
  void fieldRowHasCorrectFieldName() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("repo", row.get(3)); // field_name at index 3
  }

  @Test
  void fieldRowHasCorrectFieldType() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("com.example.app.OrderRepository", row.get(4)); // field_type at index 4
  }

  @Test
  void fieldRowIsNotStatic() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("false", row.get(5)); // is_static at index 5
  }

  @Test
  void fieldRowVisibilityIsPrivate() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("private", row.get(6)); // visibility at index 6
  }

  @Test
  void fieldRowScopeIsApp() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    assertEquals("app", row.get(7)); // scope at index 7
  }

  @Test
  void fieldRowFieldSigFormat() {
    FieldRowExtractor ex = new FieldRowExtractor(appClassNames);
    List<String> row = ex.fieldRow(repoField);
    // field_sig format: <ClassName: type fieldName>
    assertEquals(
        "<com.example.app.OrderService: com.example.app.OrderRepository repo>", row.get(1));
  }

  @Test
  void fieldRowScopeIsDepWhenClassNotInAppClassNames() {
    // Construct extractor with empty app class names so OrderService is not an app class
    FieldRowExtractor ex = new FieldRowExtractor(Set.of());
    List<String> row = ex.fieldRow(repoField);
    assertEquals("dep", row.get(7)); // scope at index 7
  }

  // OrderService has no static fields, so no is_static="true" test is applicable here.
  // If a static field fixture is added in the future, add a test asserting
  // row.get(5).equals("true").
}
