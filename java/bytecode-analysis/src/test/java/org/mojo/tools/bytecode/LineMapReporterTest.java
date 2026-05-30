package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.MethodLineMap;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class LineMapReporterTest {

  private static LineMapReporter reporter;
  private static final String ORDER_SERVICE = "com.example.app.OrderService";

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    JavaView view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    reporter = new LineMapReporter(view, new StmtAnalyzer());
  }

  @Nested
  class DumpLineMap {
    @Test
    void returnsClassNameAndMethodCount() {
      Map<String, Object> result = reporter.dumpLineMap(ORDER_SERVICE);
      assertEquals(ORDER_SERVICE, result.get("class"));
      assertTrue(result.containsKey("methodCount"));
    }

    @Test
    void methodsListHasExpectedSize() {
      Map<String, Object> result = reporter.dumpLineMap(ORDER_SERVICE);
      @SuppressWarnings("unchecked")
      List<MethodLineMap> methods = (List<MethodLineMap>) result.get("methods");
      int methodCount = (int) result.get("methodCount");
      assertEquals(methodCount, methods.size());
    }

    @Test
    void eachMethodEntryHasRequiredFields() {
      Map<String, Object> result = reporter.dumpLineMap(ORDER_SERVICE);
      @SuppressWarnings("unchecked")
      List<MethodLineMap> methods = (List<MethodLineMap>) result.get("methods");
      assertFalse(methods.isEmpty());
      MethodLineMap first = methods.get(0);
      assertNotNull(first.method());
      assertTrue(first.lineStart() > 0);
      assertNotNull(first.lineMap());
      assertFalse(first.lineMap().isEmpty());
    }

    @Test
    void throws_whenClassNotFound() {
      assertThrows(RuntimeException.class, () -> reporter.dumpLineMap("com.example.NoSuch"));
    }
  }
}
