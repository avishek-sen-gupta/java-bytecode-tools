package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class StmtAnalyzerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final StmtAnalyzer analyzer = new StmtAnalyzer();
  private static JavaView view;
  private static List<Stmt> orderServiceStmts;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    ClassType type = view.getIdentifierFactory().getClassType("com.example.app.OrderService");
    JavaSootClass cls = view.getClass(type).orElseThrow();
    SootMethod method =
        cls.getMethods().stream()
            .filter(m -> m.getName().equals("processOrder") && m.hasBody())
            .findFirst()
            .orElseThrow();
    orderServiceStmts = new ArrayList<>(method.getBody().getStmtGraph().getNodes());
  }

  @Nested
  class BuildStmtDetails {
    @Test
    void returnsOneEntryPerStmt() {
      List<StmtDetail> details = analyzer.buildStmtDetails(orderServiceStmts);
      assertEquals(orderServiceStmts.size(), details.size());
    }

    @Test
    void everyEntryHasLineAndJimple() {
      List<StmtDetail> details = analyzer.buildStmtDetails(orderServiceStmts);
      assertTrue(details.stream().allMatch(d -> d.line() >= 0));
      assertTrue(details.stream().allMatch(d -> d.jimple() != null));
    }

    @Test
    void doesNotMutateInput() {
      List<Stmt> copy = new ArrayList<>(orderServiceStmts);
      analyzer.buildStmtDetails(orderServiceStmts);
      assertEquals(copy, orderServiceStmts);
    }
  }

  @Nested
  class DeduplicateToSourceLines {
    @Test
    void mergesConsecutiveSameLineEntries() {
      List<StmtDetail> input =
          List.of(
              new StmtDetail(10, "stmt1", "com.Foo.bar", 0, null),
              new StmtDetail(10, "stmt2", "com.Foo.baz", 0, null),
              new StmtDetail(11, "stmt3", null, 0, null));
      List<SourceLine> result = analyzer.deduplicateToSourceLines(input);
      assertEquals(2, result.size());
      assertEquals(10, result.get(0).line());
      assertEquals(2, result.get(0).calls().size());
    }

    @Test
    void doesNotMergeDifferentLines() {
      List<StmtDetail> input =
          List.of(
              new StmtDetail(10, "stmt1", null, 0, null),
              new StmtDetail(11, "stmt2", null, 0, null));
      assertEquals(2, analyzer.deduplicateToSourceLines(input).size());
    }
  }

  @Nested
  class MinMaxLine {
    @Test
    void minLine_returnsSmallestPositiveLine() {
      int min = analyzer.minLine(orderServiceStmts);
      assertTrue(min > 0);
      assertTrue(
          orderServiceStmts.stream()
              .mapToInt(analyzer::stmtLine)
              .filter(l -> l > 0)
              .allMatch(l -> l >= min));
    }

    @Test
    void maxLine_returnsLargestLine() {
      int max = analyzer.maxLine(orderServiceStmts);
      assertTrue(orderServiceStmts.stream().mapToInt(analyzer::stmtLine).allMatch(l -> l <= max));
    }

    @Test
    void minLine_isAtMostMaxLine() {
      assertTrue(analyzer.minLine(orderServiceStmts) <= analyzer.maxLine(orderServiceStmts));
    }
  }

  @Nested
  class StmtsAtLine {
    @Test
    void returnsStmtsAtGivenLine() {
      SootMethod method =
          view
              .getClass(view.getIdentifierFactory().getClassType("com.example.app.OrderService"))
              .orElseThrow()
              .getMethods()
              .stream()
              .filter(m -> m.getName().equals("processOrder") && m.hasBody())
              .findFirst()
              .orElseThrow();
      StmtGraph<?> graph = method.getBody().getStmtGraph();
      int anyLine =
          orderServiceStmts.stream()
              .mapToInt(analyzer::stmtLine)
              .filter(l -> l > 0)
              .findFirst()
              .orElseThrow();

      List<Stmt> result = analyzer.stmtsAtLine(graph, anyLine);

      assertFalse(result.isEmpty());
      assertTrue(result.stream().allMatch(s -> analyzer.stmtLine(s) == anyLine));
    }
  }

  @Nested
  class TypedRecords {
    @Test
    void buildStmtDetails_returns_typed_records() {
      List<StmtDetail> details = analyzer.buildStmtDetails(orderServiceStmts);
      assertFalse(details.isEmpty());
      StmtDetail first = details.get(0);
      assertTrue(first.line() > 0);
      assertFalse(first.jimple().isBlank());
    }

    @Test
    void deduplicateToSourceLines_returns_typed_records() {
      List<StmtDetail> details = analyzer.buildStmtDetails(orderServiceStmts);
      List<SourceLine> lines = analyzer.deduplicateToSourceLines(details);
      assertFalse(lines.isEmpty());
      assertTrue(lines.stream().allMatch(l -> l.line() > 0));
    }
  }

  @Nested
  class ToSourceLines {
    @Test
    void equalsDeduplicateOfBuildStmtDetails_onOrderService() {
      List<SourceLine> viaDetails =
          analyzer.deduplicateToSourceLines(analyzer.buildStmtDetails(orderServiceStmts));
      List<SourceLine> direct = analyzer.toSourceLines(orderServiceStmts);
      assertEquals(viaDetails, direct);
    }

    @Test
    void equalsDeduplicateOfBuildStmtDetails_onEveryFixtureMethod() {
      List<SootMethod> methods = new ArrayList<>();
      view.getClasses()
          .forEach(c -> c.getMethods().stream().filter(SootMethod::hasBody).forEach(methods::add));
      assertFalse(methods.isEmpty(), "fixture must expose methods, else this test proves nothing");
      int compared = 0;
      for (SootMethod m : methods) {
        List<Stmt> stmts = new ArrayList<>(m.getBody().getStmtGraph().getStmts());
        List<SourceLine> viaDetails =
            analyzer.deduplicateToSourceLines(analyzer.buildStmtDetails(stmts));
        assertEquals(viaDetails, analyzer.toSourceLines(stmts), "mismatch for " + m.getSignature());
        compared++;
      }
      assertEquals(methods.size(), compared, "must compare every method with a body");
    }

    @Test
    void doesNotMutateInput() {
      List<Stmt> copy = new ArrayList<>(orderServiceStmts);
      analyzer.toSourceLines(orderServiceStmts);
      assertEquals(copy, orderServiceStmts);
    }
  }
}
