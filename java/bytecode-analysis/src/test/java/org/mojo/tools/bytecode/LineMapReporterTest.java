package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.LineMapOutput;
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
      LineMapOutput result = reporter.dumpLineMap(ORDER_SERVICE);
      assertEquals(ORDER_SERVICE, result.className());
      assertTrue(result.methodCount() > 0);
    }

    @Test
    void methodsListHasExpectedSize() {
      LineMapOutput result = reporter.dumpLineMap(ORDER_SERVICE);
      assertEquals(result.methodCount(), result.methods().size());
    }

    @Test
    void eachMethodEntryHasRequiredFields() {
      LineMapOutput result = reporter.dumpLineMap(ORDER_SERVICE);
      assertFalse(result.methods().isEmpty());
      MethodLineMap first = result.methods().get(0);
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
