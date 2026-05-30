package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class ForwardTracerTest {

  private final ForwardTracer tracer = new ForwardTracer();

  @Nested
  class ExtractClassName {

    @Test
    void extractsSimpleClassName() {
      assertEquals("com.example.Foo", tracer.extractClassName("<com.example.Foo: void bar(int)>"));
    }

    @Test
    void extractsNestedClassName() {
      assertEquals(
          "com.example.Outer$Inner",
          tracer.extractClassName("<com.example.Outer$Inner: int compute()>"));
    }

    @Test
    void extractsDefaultPackageClassName() {
      assertEquals("Foo", tracer.extractClassName("<Foo: void main(java.lang.String[])>"));
    }
  }

  @Nested
  class ExtractMethodName {

    @Test
    void extractsSimpleMethodName() {
      assertEquals("bar", tracer.extractMethodName("<com.example.Foo: void bar(int)>"));
    }

    @Test
    void extractsInitMethodName() {
      assertEquals("<init>", tracer.extractMethodName("<com.example.Foo: void <init>()>"));
    }

    @Test
    void extractsMethodWithReturnType() {
      assertEquals(
          "process", tracer.extractMethodName("<com.example.Svc: java.lang.String process(int)>"));
    }
  }

  @Nested
  class BuildBlockTrace {

    private static JavaView view;
    private static SootMethod processOrderMethod;

    @BeforeAll
    static void setUp() {
      String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
      ClassType type = view.getIdentifierFactory().getClassType("com.example.app.OrderService");
      JavaSootClass cls = view.getClass(type).orElseThrow();
      processOrderMethod =
          cls.getMethods().stream()
              .filter(m -> m.getName().equals("processOrder") && m.hasBody())
              .findFirst()
              .orElseThrow();
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsBlocksAndEdgesKeys() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(processOrderMethod);

      assertTrue(result.containsKey("blocks"));
      assertTrue(result.containsKey("edges"));
      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      assertFalse(blocks.isEmpty(), "should have at least one block");
      assertTrue(blocks.get(0).containsKey("id"), "each block should have an id");
      assertTrue(blocks.get(0).containsKey("stmts"), "each block should have stmts");
    }

    @Test
    @SuppressWarnings("unchecked")
    void blocksHaveHeadStmtIdAsBlockId() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(processOrderMethod);

      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      for (Map<String, Object> block : blocks) {
        String blockId = (String) block.get("id");
        List<Map<String, Object>> stmts = (List<Map<String, Object>>) block.get("stmts");
        assertFalse(stmts.isEmpty(), "block must have statements");
        assertEquals(stmts.get(0).get("stmtId"), blockId, "block id must equal head stmt id");
        assertTrue(blockId.contains("#s"), "block id must be a stmtId (contains #s)");
      }
    }

    @Test
    @SuppressWarnings("unchecked")
    void edgesReferenceValidBlockIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(processOrderMethod);

      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      List<Map<String, Object>> edges = (List<Map<String, Object>>) result.get("edges");
      java.util.Set<String> blockIds = new java.util.HashSet<>();
      for (Map<String, Object> b : blocks) {
        blockIds.add((String) b.get("id"));
      }
      for (Map<String, Object> edge : edges) {
        assertTrue(blockIds.contains(edge.get("fromBlock")), "fromBlock must be a valid block ID");
        assertTrue(blockIds.contains(edge.get("toBlock")), "toBlock must be a valid block ID");
      }
    }

    @Test
    @SuppressWarnings("unchecked")
    void emittedStatementsIncludeDeterministicGlobalStmtIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(processOrderMethod);

      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      String methodSignature = processOrderMethod.getSignature().toString();
      int stmtCount = 0;
      for (Map<String, Object> block : blocks) {
        List<Map<String, Object>> stmts = (List<Map<String, Object>>) block.get("stmts");
        for (int i = 0; i < stmts.size(); i++) {
          Map<String, Object> stmt = stmts.get(i);
          assertEquals(methodSignature + "#s" + stmtCount, stmt.get("stmtId"));
          stmtCount++;
        }
      }
      assertTrue(stmtCount > 0, "fixture method should emit statements");
    }
  }

  @Nested
  class TrapEdges {

    private static JavaView view;
    private static SootMethod handleExceptionMethod;

    @BeforeAll
    static void setUp() {
      String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
      ClassType type = view.getIdentifierFactory().getClassType("com.example.app.ExceptionService");
      JavaSootClass cls = view.getClass(type).orElseThrow();
      handleExceptionMethod =
          cls.getMethods().stream()
              .filter(m -> m.getName().equals("handleException") && m.hasBody())
              .findFirst()
              .orElseThrow();
    }

    @Test
    @SuppressWarnings("unchecked")
    void trapEdgesAppearsInEdgesList() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(handleExceptionMethod);

      List<Map<String, Object>> edges = (List<Map<String, Object>>) result.get("edges");
      List<Map<String, Object>> trapEdges =
          edges.stream().filter(e -> "trap".equals(e.get("kind"))).toList();

      assertFalse(trapEdges.isEmpty(), "edges should contain at least one trap edge");
    }

    @Test
    @SuppressWarnings("unchecked")
    void trapEdgesHaveTrapTypeField() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(handleExceptionMethod);

      List<Map<String, Object>> edges = (List<Map<String, Object>>) result.get("edges");
      List<Map<String, Object>> trapEdges =
          edges.stream().filter(e -> "trap".equals(e.get("kind"))).toList();

      for (Map<String, Object> e : trapEdges) {
        assertNotNull(e.get("trapType"), "trap edge must have trapType");
        assertFalse(((String) e.get("trapType")).isEmpty(), "trapType must not be empty");
      }
    }

    @Test
    @SuppressWarnings("unchecked")
    void coveredBlocksIncludesFirstTryBlockAndExcludesPreTryPreamble() {
      // B0 is the method preamble (loads parameter i) — it precedes the try body and must NOT
      // be in coveredBlocks for any trap.
      // B1 is the first block of the try body (JIfStmt i<=0) — it must be in coveredBlocks.
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(handleExceptionMethod);
      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      List<Map<String, Object>> traps = (List<Map<String, Object>>) result.get("traps");
      assertFalse(traps.isEmpty(), "should have traps");
      String preambleId = (String) blocks.get(0).get("id");
      String firstTryBlockId = (String) blocks.get(1).get("id");
      for (Map<String, Object> trap : traps) {
        List<String> covered = (List<String>) trap.get("coveredBlocks");
        assertFalse(
            covered.contains(preambleId),
            "pre-try preamble must not be in covered for trap: " + trap.get("type"));
        assertTrue(
            covered.contains(firstTryBlockId),
            "first try block must be in covered for trap: " + trap.get("type"));
      }
    }

    @Test
    @SuppressWarnings("unchecked")
    void trapEdgesHaveValidBlockIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  "com.example.app",
                  null));
      Map<String, Object> result = ft.buildBlockTrace(handleExceptionMethod);

      List<Map<String, Object>> blocks = (List<Map<String, Object>>) result.get("blocks");
      List<Map<String, Object>> edges = (List<Map<String, Object>>) result.get("edges");
      java.util.Set<String> blockIds = new java.util.HashSet<>();
      for (Map<String, Object> b : blocks) {
        blockIds.add((String) b.get("id"));
      }

      List<Map<String, Object>> trapEdges =
          edges.stream().filter(e -> "trap".equals(e.get("kind"))).toList();
      for (Map<String, Object> e : trapEdges) {
        assertTrue(
            blockIds.contains(e.get("fromBlock")), "trap edge fromBlock must be a valid block ID");
        assertTrue(
            blockIds.contains(e.get("toBlock")), "trap edge toBlock must be a valid block ID");
      }
    }
  }

  @Nested
  class FindBlockForLine {

    private Map<String, Object> block(String id, int... lines) {
      List<Map<String, Object>> stmts =
          java.util.Arrays.stream(lines).mapToObj(l -> Map.<String, Object>of("line", l)).toList();
      return Map.of("id", id, "stmts", stmts);
    }

    @Test
    void returnsBlockIdWhenLinePresent() {
      List<Map<String, Object>> blocks = List.of(block("B0", 10, 11), block("B1", 20, 21));
      assertEquals("B1", ForwardTracer.findBlockForLine(blocks, 21));
    }

    @Test
    void returnsEmptyStringWhenNoMatch() {
      List<Map<String, Object>> blocks = List.of(block("B0", 10));
      assertEquals("", ForwardTracer.findBlockForLine(blocks, 99));
    }

    @Test
    void returnsEmptyStringForEmptyList() {
      assertEquals("", ForwardTracer.findBlockForLine(List.of(), 5));
    }
  }

  @Nested
  class FirstBlockId {

    @Test
    void returnsFirstBlockId() {
      List<Map<String, Object>> blocks = List.of(Map.of("id", "B0"), Map.of("id", "B1"));
      assertEquals("B0", ForwardTracer.firstBlockId(blocks));
    }

    @Test
    void returnsEmptyStringForEmptyList() {
      assertEquals("", ForwardTracer.firstBlockId(List.of()));
    }
  }

  @Nested
  class FillCoverageGaps {

    // B0 → B1 → B2 where B1 and B2 are explicitly covered (try body),
    // but B0 is the method preamble before the try block.
    // B0 has no predecessors (method entry) but must NOT be added.
    @Test
    void doesNotAddEntryBlockThatPrecedesTryBody() {
      Map<String, List<String>> succMap =
          Map.of(
              "B0", List.of("B1"),
              "B1", List.of("B2"));
      Map<String, Set<String>> predMap = tracer.buildPredecessorMap(succMap);
      Set<String> covered = new LinkedHashSet<>(Set.of("B1", "B2"));
      Set<String> handlerEntries = Set.of();

      Set<String> result = tracer.fillCoverageGaps(covered, succMap, predMap, handlerEntries);

      assertFalse(result.contains("B0"), "entry block before try body must not be added");
      assertTrue(result.contains("B1"));
      assertTrue(result.contains("B2"));
    }

    // B0 → B1 → B2 → B3 where B1 and B3 are covered but B2 (intermediate) is missing.
    // The forward+backward intersection must fill in B2.
    @Test
    void fillsGapBlockWithinTryBody() {
      Map<String, List<String>> succMap =
          Map.of(
              "B0", List.of("B1"),
              "B1", List.of("B2"),
              "B2", List.of("B3"));
      Map<String, Set<String>> predMap = tracer.buildPredecessorMap(succMap);
      Set<String> covered = new LinkedHashSet<>(Set.of("B1", "B3"));
      Set<String> handlerEntries = Set.of();

      Set<String> result = tracer.fillCoverageGaps(covered, succMap, predMap, handlerEntries);

      assertTrue(result.contains("B2"), "intermediate gap block must be filled");
      assertFalse(result.contains("B0"), "entry block before try body must not be added");
    }

    // Handler entries must never be added even if they are forward+backward reachable.
    @Test
    void doesNotAddHandlerEntries() {
      Map<String, List<String>> succMap =
          Map.of(
              "B1", List.of("B2"),
              "B2", List.of("B3"),
              "H0", List.of("B3"));
      Map<String, Set<String>> predMap = tracer.buildPredecessorMap(succMap);
      Set<String> covered = new LinkedHashSet<>(Set.of("B1", "B2", "B3"));
      Set<String> handlerEntries = Set.of("H0");

      Set<String> result = tracer.fillCoverageGaps(covered, succMap, predMap, handlerEntries);

      assertFalse(result.contains("H0"), "handler entry must never be added to covered");
    }

    // Original covered set is preserved unchanged.
    @Test
    void preservesOriginalCoveredBlocks() {
      Map<String, List<String>> succMap = Map.of("B0", List.of("B1"));
      Map<String, Set<String>> predMap = tracer.buildPredecessorMap(succMap);
      Set<String> covered = new LinkedHashSet<>(Set.of("B0", "B1"));
      Set<String> handlerEntries = Set.of();

      Set<String> result = tracer.fillCoverageGaps(covered, succMap, predMap, handlerEntries);

      assertTrue(result.containsAll(covered), "all originally covered blocks must remain");
    }
  }
}
