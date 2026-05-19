package tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.model.SootClass;
import sootup.core.model.SootMethod;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class UsageRowExtractorTest {

  static SootMethod processOrder;

  @BeforeAll
  static void loadFixtures() {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    AnalysisInputLocation loc = new JavaClassPathAnalysisInputLocation(fixtures);
    JavaView view = new JavaView(List.of(loc));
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
  void invocationRowsNonEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.invocationRows(processOrder);
    assertFalse(rows.isEmpty(), "processOrder calls repo.findById, repo.save, transform");
  }

  @Test
  void invocationRowHasCorrectColumnCount() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.invocationRows(processOrder);
    // id, stmt_id, method_sig, invoke_kind, target_sig = 5 columns
    rows.forEach(row -> assertEquals(5, row.size(), "invocation row: " + row));
  }

  @Test
  void invocationKindIsRecognized() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.invocationRows(processOrder);
    Set<String> valid = Set.of("virtual", "static", "interface", "special", "dynamic");
    rows.forEach(
        row -> assertTrue(valid.contains(row.get(3)), "unexpected invoke_kind: " + row.get(3)));
  }

  @Test
  void fieldReadRowsNonEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.fieldReadRows(processOrder);
    // processOrder reads the 'repo' field
    assertFalse(rows.isEmpty(), "processOrder reads repo field");
  }

  @Test
  void fieldReadRowHasCorrectColumnCount() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.fieldReadRows(processOrder);
    // id, stmt_id, method_sig, field_sig, base_local = 5 columns
    rows.forEach(row -> assertEquals(5, row.size(), "field_read row: " + row));
  }

  @Test
  void invocationArgRowsNonEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    // processOrder calls findById(id), transform(order), save(result) — all have args
    List<List<String>> rows = ex.invocationArgRows(processOrder);
    assertFalse(rows.isEmpty(), "processOrder invocations pass arguments");
  }

  @Test
  void invocationArgRowHasCorrectColumnCount() {
    UsageRowExtractor ex = new UsageRowExtractor();
    List<List<String>> rows = ex.invocationArgRows(processOrder);
    // id, stmt_id, position, arg_local, arg_type = 5 columns
    rows.forEach(row -> assertEquals(5, row.size(), "invocation_arg row: " + row));
  }

  @Test
  void fieldWriteRowsEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    // processOrder reads the repo field but never writes an instance field
    List<List<String>> rows = ex.fieldWriteRows(processOrder);
    assertTrue(rows.isEmpty(), "processOrder has no instance field writes");
  }

  @Test
  void staticFieldReadRowsEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    // OrderService has no static field accesses
    List<List<String>> rows = ex.staticFieldReadRows(processOrder);
    assertTrue(rows.isEmpty(), "processOrder has no static field reads");
  }

  @Test
  void staticFieldWriteRowsEmptyForProcessOrder() {
    UsageRowExtractor ex = new UsageRowExtractor();
    // OrderService has no static field writes
    List<List<String>> rows = ex.staticFieldWriteRows(processOrder);
    assertTrue(rows.isEmpty(), "processOrder has no static field writes");
  }
}
