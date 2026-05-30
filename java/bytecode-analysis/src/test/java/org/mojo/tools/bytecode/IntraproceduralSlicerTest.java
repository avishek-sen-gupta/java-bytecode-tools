package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.MethodTrace;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.TracePath;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class IntraproceduralSlicerTest {

  private static IntraproceduralSlicer slicer;
  private static MethodResolver resolver;
  private static StmtAnalyzer stmtAnalyzer;
  private static final String ORDER_SERVICE = "com.example.app.OrderService";

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    JavaView view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    stmtAnalyzer = new StmtAnalyzer();
    resolver = new MethodResolver(view, stmtAnalyzer);
    slicer = new IntraproceduralSlicer(view, resolver, stmtAnalyzer);
  }

  @Nested
  class Trace {
    @Test
    void returnsResultWithClassAndLineFields() {
      int toLine = anyLineIn(ORDER_SERVICE, "processOrder");
      IntraTrace result = slicer.trace(ORDER_SERVICE, -1, toLine);
      assertEquals(ORDER_SERVICE, result.className());
      assertEquals(-1, result.fromLine());
      assertEquals(toLine, result.toLine());
    }

    @Test
    void returnsNonEmptyTraces_whenToLineExistsInMethod() {
      int toLine = anyLineIn(ORDER_SERVICE, "processOrder");
      IntraTrace result = slicer.trace(ORDER_SERVICE, -1, toLine);
      assertFalse(result.traces().isEmpty());
    }

    @Test
    void tracesContainMethodAndSourceTraceFields() {
      int toLine = anyLineIn(ORDER_SERVICE, "processOrder");
      IntraTrace result = slicer.trace(ORDER_SERVICE, -1, toLine);
      MethodTrace first = result.traces().get(0);
      assertEquals("processOrder", first.method());
      assertTrue(first.paths().size() > 0, "paths must be non-empty");
      TracePath path = first.paths().get(0);
      assertFalse(path.sourceTrace().isEmpty(), "sourceTrace must not be empty");
      assertFalse(path.stmtDetails().isEmpty(), "stmtDetails must not be empty");
    }

    @Test
    void throws_whenClassNotFound() {
      assertThrows(RuntimeException.class, () -> slicer.trace("com.example.NoSuch", -1, 10));
    }
  }

  @Nested
  class BacktrackBehavior {

    @Test
    void trace_sameFromAndToLine_sourceTraceHasExactlyOneLine() {
      int line = anyLineIn(ORDER_SERVICE, "processOrder");
      IntraTrace result = slicer.trace(ORDER_SERVICE, line, line);
      assertFalse(result.traces().isEmpty());
      List<TracePath> paths = result.traces().get(0).paths();
      assertFalse(paths.isEmpty());
      assertEquals(1, paths.get(0).sourceTrace().size());
    }

    @Test
    void trace_boundedFromBeforeTo_hasPositiveStmtCount() {
      int minLine = minLineIn(ORDER_SERVICE, "processOrder");
      int maxLine = anyLineIn(ORDER_SERVICE, "processOrder");
      int stmtCount = totalStmtCount(slicer.trace(ORDER_SERVICE, minLine, maxLine));
      assertTrue(stmtCount > 0, "Expected bounded trace to contain at least one statement");
    }

    @Test
    void trace_bounded_toLineIsIncludedInSourceTrace() {
      int minLine = minLineIn(ORDER_SERVICE, "processOrder");
      int maxLine = anyLineIn(ORDER_SERVICE, "processOrder");
      List<Integer> lines = sourceLinesIn(slicer.trace(ORDER_SERVICE, minLine, maxLine));
      assertTrue(
          lines.contains(maxLine), "Expected toLine " + maxLine + " in sourceTrace " + lines);
    }
  }

  @Nested
  class PathEnumeration {

    private static final String FIXTURE = "com.example.app.ReachingConditionsFixture";

    @Test
    void diamondMethod_producesTwoPaths() {
      IntraTrace result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
      List<TracePath> paths = result.traces().get(0).paths();
      assertEquals(2, paths.size());
    }

    @Test
    void linearMethod_producesOnePath() {
      IntraTrace result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "fieldAccess"));
      List<TracePath> paths = result.traces().get(0).paths();
      assertEquals(1, paths.size());
    }

    @Test
    void methodTrace_hasPaths_notFlatStmtCount() {
      IntraTrace result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
      MethodTrace trace = result.traces().get(0);
      assertFalse(trace.paths().isEmpty(), "trace should have non-empty paths");
      assertTrue(trace.paths().get(0).stmtCount() > 0, "stmtCount should be inside paths");
    }

    @Test
    void eachPath_hasStmtCountAndSourceTrace() {
      IntraTrace result = slicer.trace(FIXTURE, -1, maxLineIn(FIXTURE, "branchThenSink"));
      result.traces().stream()
          .flatMap(mt -> mt.paths().stream())
          .forEach(
              path -> {
                assertTrue(path.stmtCount() > 0, "stmtCount must be positive");
                assertFalse(path.sourceTrace().isEmpty(), "sourceTrace must not be empty");
                assertFalse(path.stmtDetails().isEmpty(), "stmtDetails must not be empty");
              });
    }
  }

  private static int anyLineIn(String className, String methodName) {
    return resolver
        .resolveByName(className, methodName)
        .getBody()
        .getStmtGraph()
        .getNodes()
        .stream()
        .mapToInt(stmtAnalyzer::stmtLine)
        .filter(l -> l > 0)
        .max()
        .orElseThrow();
  }

  private static int maxLineIn(String className, String methodName) {
    return anyLineIn(className, methodName);
  }

  private static int minLineIn(String className, String methodName) {
    return resolver
        .resolveByName(className, methodName)
        .getBody()
        .getStmtGraph()
        .getNodes()
        .stream()
        .mapToInt(stmtAnalyzer::stmtLine)
        .filter(l -> l > 0)
        .min()
        .orElseThrow();
  }

  private static int totalStmtCount(IntraTrace result) {
    return result.traces().stream()
        .flatMap(t -> t.paths().stream())
        .mapToInt(TracePath::stmtCount)
        .sum();
  }

  private static List<Integer> sourceLinesIn(IntraTrace result) {
    return result.traces().stream()
        .flatMap(t -> t.paths().stream())
        .flatMap(p -> p.sourceTrace().stream())
        .map(SourceLine::line)
        .collect(java.util.stream.Collectors.toList());
  }
}
