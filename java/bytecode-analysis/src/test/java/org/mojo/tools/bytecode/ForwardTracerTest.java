package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgBlock;
import org.mojo.tools.bytecode.output.CfgChild;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class ForwardTracerTest {

  private final ForwardTracer tracer = new ForwardTracer();

  @Nested
  class BuildChildNode {

    @Test
    void normalClassificationSetsRef() {
      CfgChild child =
          tracer.buildChildNode(
              "<com.example.Foo: void bar(int)>", Classification.NORMAL, 42, "sig#s0");
      assertEquals("com.example.Foo", child.className());
      assertEquals("bar", child.method());
      assertEquals("<com.example.Foo: void bar(int)>", child.methodSignature());
      assertEquals(42, child.callSiteLine());
      assertEquals("sig#s0", child.callSiteStmtId());
      assertEquals(Boolean.TRUE, child.ref());
      assertNull(child.cycle());
      assertNull(child.filtered());
    }

    @Test
    void cycleClassificationSetsCycle() {
      CfgChild child =
          tracer.buildChildNode("<com.example.Foo: void bar(int)>", Classification.CYCLE, 0, "");
      assertNull(child.callSiteLine());
      assertNull(child.ref());
      assertEquals(Boolean.TRUE, child.cycle());
      assertNull(child.filtered());
    }

    @Test
    void filteredClassificationSetsFiltered() {
      CfgChild child =
          tracer.buildChildNode(
              "<com.example.Foo: void bar(int)>", Classification.FILTERED, 5, "sig#s1");
      assertEquals(5, child.callSiteLine());
      assertNull(child.ref());
      assertNull(child.cycle());
      assertEquals(Boolean.TRUE, child.filtered());
    }

    @Test
    void zeroCallSiteLineYieldsNullCallSiteLine() {
      CfgChild child =
          tracer.buildChildNode("<com.example.Foo: void bar(int)>", Classification.NORMAL, 0, "");
      assertNull(child.callSiteLine());
    }

    @Test
    void emptyStmtIdYieldsNullCallSiteStmtId() {
      CfgChild child =
          tracer.buildChildNode("<com.example.Foo: void bar(int)>", Classification.NORMAL, 3, "");
      assertNull(child.callSiteStmtId());
    }
  }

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
    void returnsBlocksAndEdgesKeys() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(processOrderMethod);

      assertFalse(result.blocks().isEmpty(), "should have at least one block");
      assertFalse(result.blocks().get(0).id().isEmpty(), "each block should have an id");
      assertFalse(result.blocks().get(0).stmts().isEmpty(), "each block should have stmts");
    }

    @Test
    void blocksHaveHeadStmtIdAsBlockId() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(processOrderMethod);

      for (CfgBlock block : result.blocks()) {
        assertFalse(block.stmts().isEmpty(), "block must have statements");
        assertEquals(block.stmts().get(0).stmtId(), block.id(), "block id must equal head stmt id");
        assertTrue(block.id().contains("#s"), "block id must be a stmtId (contains #s)");
      }
    }

    @Test
    void edgesReferenceValidBlockIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(processOrderMethod);

      Set<String> blockIds =
          result.blocks().stream().map(CfgBlock::id).collect(java.util.stream.Collectors.toSet());
      for (CfgEdge edge : result.edges()) {
        assertTrue(blockIds.contains(edge.fromBlock()), "fromBlock must be a valid block ID");
        assertTrue(blockIds.contains(edge.toBlock()), "toBlock must be a valid block ID");
      }
    }

    @Test
    void emittedStatementsIncludeDeterministicGlobalStmtIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(processOrderMethod);

      String methodSignature = processOrderMethod.getSignature().toString();
      int stmtCount = 0;
      for (CfgBlock block : result.blocks()) {
        for (int i = 0; i < block.stmts().size(); i++) {
          assertEquals(methodSignature + "#s" + stmtCount, block.stmts().get(i).stmtId());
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
    void trapEdgesAppearsInEdgesList() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);

      List<CfgEdge> trapEdges =
          result.edges().stream().filter(e -> "trap".equals(e.kind())).toList();

      assertFalse(trapEdges.isEmpty(), "edges should contain at least one trap edge");
    }

    @Test
    void trapEdgesHaveTrapTypeField() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);

      List<CfgEdge> trapEdges =
          result.edges().stream().filter(e -> "trap".equals(e.kind())).toList();

      for (CfgEdge e : trapEdges) {
        assertNotNull(e.trapType(), "trap edge must have trapType");
        assertFalse(e.trapType().isEmpty(), "trapType must not be empty");
      }
    }

    @Test
    void coveredBlocksIncludesFirstTryBlockAndExcludesPreTryPreamble() {
      // B0 is the method preamble (loads parameter i) — it precedes the try body and must NOT
      // be in coveredBlocks for any trap.
      // B1 is the first block of the try body (JIfStmt i<=0) — it must be in coveredBlocks.
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);
      List<CfgBlock> blocks = result.blocks();
      List<TrapHandler> traps = result.traps();
      assertFalse(traps.isEmpty(), "should have traps");
      String preambleId = blocks.get(0).id();
      String firstTryBlockId = blocks.get(1).id();
      for (TrapHandler trap : traps) {
        assertFalse(
            trap.coveredBlocks().contains(preambleId),
            "pre-try preamble must not be in covered for trap: " + trap.type());
        assertTrue(
            trap.coveredBlocks().contains(firstTryBlockId),
            "first try block must be in covered for trap: " + trap.type());
      }
    }

    @Test
    void trapEdgesHaveValidBlockIds() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);

      Set<String> blockIds =
          result.blocks().stream().map(CfgBlock::id).collect(java.util.stream.Collectors.toSet());

      List<CfgEdge> trapEdges =
          result.edges().stream().filter(e -> "trap".equals(e.kind())).toList();
      for (CfgEdge e : trapEdges) {
        assertTrue(
            blockIds.contains(e.fromBlock()), "trap edge fromBlock must be a valid block ID");
        assertTrue(blockIds.contains(e.toBlock()), "trap edge toBlock must be a valid block ID");
      }
    }

    @Test
    void trapEdgesHaveSeparateKindAndTrapType() {
      ForwardTracer ft =
          new ForwardTracer(
              new BytecodeTracer(
                  Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                  List.of("com.example.app"),
                  null));
      BlockTrace result = ft.buildBlockTrace(handleExceptionMethod);
      List<CfgEdge> trapEdges =
          result.edges().stream().filter(e -> "trap".equals(e.kind())).toList();
      assertFalse(trapEdges.isEmpty(), "method with try-catch must have trap edges");
      assertEquals("trap", trapEdges.get(0).kind());
      assertNotNull(trapEdges.get(0).trapType(), "trap edge must have trapType");
      assertFalse(trapEdges.get(0).trapType().isBlank());
    }
  }

  @Nested
  class MethodCfgEdgesTyped {

    @Test
    void methodCfgEdgesFieldIsListOfCfgEdge() {
      // Verifies at compile time that MethodCfg.edges() returns List<CfgEdge>, not List<Map<...>>.
      // If MethodCfg.edges is still List<Map<String,Object>>, this test will not compile.
      CfgEdge edge = new CfgEdge("B0", "B1", null, null, null);
      org.mojo.tools.bytecode.output.MethodCfg cfg =
          new org.mojo.tools.bytecode.output.MethodCfg(
              "com.example.Foo",
              "bar",
              "<com.example.Foo: void bar()>",
              1,
              5,
              5,
              List.of(),
              List.of(),
              List.of(edge),
              List.of(),
              List.of());
      List<CfgEdge> edges = cfg.edges();
      assertFalse(edges.isEmpty());
      assertEquals("B0", edges.get(0).fromBlock());
      assertEquals("B1", edges.get(0).toBlock());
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

  @Nested
  class LoadCallGraphMaps {

    @TempDir Path tempDir;

    private Path writeJson(String json) throws IOException {
      Path file = tempDir.resolve("callgraph.json");
      Files.writeString(file, json);
      return file;
    }

    @Test
    void throwsClearMessageWhenCallsitesKeyMissing() throws IOException {
      Path cache = writeJson("{\"callees\": {}}");
      RuntimeException ex =
          assertThrows(RuntimeException.class, () -> tracer.loadCallGraphMaps(cache));
      assertTrue(ex.getMessage().contains("predates the per-call-site schema"));
      assertTrue(ex.getMessage().contains("buildcg"));
    }

    @Test
    void throwsClearMessageWhenCallsitesIsScalarValued() throws IOException {
      Path cache =
          writeJson(
              "{\"callees\": {}, \"callsites\": {\"<A: void a()>\": {\"<B: void b()>\": 42}}}");
      RuntimeException ex =
          assertThrows(RuntimeException.class, () -> tracer.loadCallGraphMaps(cache));
      assertTrue(ex.getMessage().contains("predates the per-call-site schema"));
    }

    @Test
    void throwsClearMessageWhenCallsitesIsPlainIntListValued() throws IOException {
      // The OLD per-call-site schema: a list of raw line ints, not {stmtId, line} objects.
      Path cache =
          writeJson(
              "{\"callees\": {\"<A: void a()>\": [\"<B: void b()>\"]}, "
                  + "\"callsites\": {\"<A: void a()>\": {\"<B: void b()>\": [10, 20]}}}");
      RuntimeException ex =
          assertThrows(RuntimeException.class, () -> tracer.loadCallGraphMaps(cache));
      assertTrue(ex.getMessage().contains("predates the per-call-site schema"));
    }

    @Test
    void loadsNormallyWhenCallsitesIsStmtObjectListValued() throws IOException {
      Path cache =
          writeJson(
              "{\"callees\": {\"<A: void a()>\": [\"<B: void b()>\"]}, "
                  + "\"callsites\": {\"<A: void a()>\": {\"<B: void b()>\": "
                  + "[{\"stmtId\": \"<A: void a()>#s0\", \"line\": 10}, "
                  + "{\"stmtId\": \"<A: void a()>#s1\", \"line\": 20}]}}}");
      ForwardTracer.CallGraphMaps maps = tracer.loadCallGraphMaps(cache);
      assertEquals(List.of("<B: void b()>"), maps.callees().get("<A: void a()>"));
      assertEquals(
          List.of(
              new CallGraphBuilder.CallSiteRef("<A: void a()>#s0", 10),
              new CallGraphBuilder.CallSiteRef("<A: void a()>#s1", 20)),
          maps.callsites().get("<A: void a()>").get("<B: void b()>"));
    }

    @Test
    void parsesSeededTo() throws IOException {
      Path cache =
          writeJson(
              "{\"callees\": {\"<A: void a()>\": [\"<B: void b()>\"]}, \"callsites\": {}, "
                  + "\"seededTo\": [\"<B: void b()>\"]}");
      ForwardTracer.CallGraphMaps maps = tracer.loadCallGraphMaps(cache);
      assertEquals(List.of("<B: void b()>"), maps.seededTo());
    }

    @Test
    void absentSeededToParsesAsEmpty() throws IOException {
      Path cache = writeJson("{\"callees\": {}, \"callsites\": {}}");
      ForwardTracer.CallGraphMaps maps = tracer.loadCallGraphMaps(cache);
      assertEquals(List.of(), maps.seededTo());
    }
  }
}
