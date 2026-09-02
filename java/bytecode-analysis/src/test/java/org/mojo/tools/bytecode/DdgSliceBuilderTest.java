package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.artifact.*;
import org.mojo.tools.bytecode.output.*;

class DdgSliceBuilderTest {

  private static final String METHOD = "<com.example.Foo: void bar()>";

  // --- helpers ---

  private static DdgNode node(String methodSig, String localId, String stmt, StmtKind kind) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        kind,
        Map.of(),
        null,
        null,
        null,
        null);
  }

  private static DdgNode callNode(String methodSig, String localId, String stmt, String targetSig) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN_INVOKE,
        Map.of("targetMethodSignature", targetSig),
        null,
        null,
        null,
        null);
  }

  private static DdgNode invokeNode(
      String methodSig, String localId, String stmt, String targetSig) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.INVOKE,
        Map.of("targetMethodSignature", targetSig),
        null,
        null,
        null,
        null);
  }

  private static DdgEdge localEdge(String fromMethod, String fromId, String toMethod, String toId) {
    return new DdgEdge(fromMethod + "#" + fromId, toMethod + "#" + toId, new LocalEdge());
  }

  private static DdgEdge heapEdge(
      String fromMethod, String fromId, String toMethod, String toId, String field) {
    return new DdgEdge(fromMethod + "#" + fromId, toMethod + "#" + toId, new HeapEdge(field));
  }

  private static Artifact artifact(
      List<CalltreeNode> calltreeNodes,
      List<CalltreeEdge> calltreeEdges,
      List<DdgNode> ddgNodes,
      List<DdgEdge> ddgEdges) {
    return new Artifact(
        Map.of("root", ""),
        new CalltreeGraph(calltreeNodes, calltreeEdges),
        new DdgGraph(ddgNodes, ddgEdges),
        Map.of());
  }

  // --- tests ---

  @Test
  void singleMethodArithmeticSlice() {
    // s0: a = 1
    // s1: b = 2
    // s2: $i0 = a + b   <- seed on $i0
    // DDG: s0 --local--> s2, s1 --local--> s2
    List<DdgNode> nodes =
        List.of(
            node(METHOD, "s0", "a = 1", StmtKind.ASSIGN),
            node(METHOD, "s1", "b = 2", StmtKind.ASSIGN),
            node(METHOD, "s2", "$i0 = a + b", StmtKind.ASSIGN));
    List<DdgEdge> edges =
        List.of(localEdge(METHOD, "s0", METHOD, "s2"), localEdge(METHOD, "s1", METHOD, "s2"));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "$i0");

    assertEquals(3, result.nodes().size());
    List<String> stmtIds = result.nodes().stream().map(SliceNode::stmtId).sorted().toList();
    assertEquals(List.of("s0", "s1", "s2"), stmtIds);
    assertEquals(2, result.edges().size());
    result.nodes().forEach(n -> assertEquals(METHOD, n.method()));

    assertEquals(METHOD, result.seed().method());
    assertEquals("$i0", result.seed().localVar());
  }

  @Test
  void seedLocalNotFoundReturnsEmpty() {
    List<DdgNode> nodes = List.of(node(METHOD, "s0", "a = 1", StmtKind.ASSIGN));
    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            List.of());

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "nonexistent");

    assertTrue(result.nodes().isEmpty());
    assertTrue(result.edges().isEmpty());
  }

  @Test
  void crossMethodParameterCrossing() {
    String CALLER = "<com.example.Caller: void main()>";
    String CALLEE = "<com.example.Bar: void bar(int)>";

    DdgNode defNode = node(CALLER, "s1", "a = 1", StmtKind.ASSIGN);
    DdgNode callSiteNode =
        invokeNode(CALLER, "s2", "virtualinvoke r0.<com.example.Bar: void bar(int)>(a)", CALLEE);
    DdgNode identityNode = node(CALLEE, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);

    List<DdgEdge> edges =
        List.of(
            localEdge(CALLER, "s1", CALLER, "s2"),
            // Pre-computed PARAM edge: reaching-def of 'a' → @parameter0 identity
            new DdgEdge(defNode.id(), identityNode.id(), new ParamEdge()));

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(CALLER, "Caller", "main", null, List.of()),
                new CalltreeNode(CALLEE, "Bar", "bar", null, List.of())),
            List.of(new CalltreeEdge(CALLER, CALLEE)),
            List.of(defNode, callSiteNode, identityNode),
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, CALLEE, "r1");

    // Should reach: p0 (identity), then via PARAM edge to s1 (def of a)
    assertEquals(2, result.nodes().size());
    List<String> stmtIds = result.nodes().stream().map(SliceNode::stmtId).sorted().toList();
    assertEquals(List.of("p0", "s1"), stmtIds);

    boolean hasParamEdge =
        result.edges().stream().anyMatch(e -> "PARAM".equals(e.edgeInfo().kind()));
    assertTrue(hasParamEdge, "param edge expected");
  }

  @Test
  void crossMethodConstantCrossing() {
    String CALLER = "<com.example.Caller: void main()>";
    String CALLEE = "<com.example.Bar: void link(java.lang.String)>";

    DdgNode callSiteNode =
        invokeNode(
            CALLER,
            "s0",
            "virtualinvoke r0.<com.example.Bar: void link(java.lang.String)>(\"PGM0001\")",
            CALLEE);
    DdgNode identityNode =
        node(CALLEE, "p0", "name := @parameter0: java.lang.String", StmtKind.IDENTITY);

    List<DdgEdge> edges =
        List.of(
            new DdgEdge(callSiteNode.id(), identityNode.id(), new ConstParamEdge("\"PGM0001\"")));

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(CALLER, "Caller", "main", null, List.of()),
                new CalltreeNode(CALLEE, "Bar", "link", null, List.of())),
            List.of(new CalltreeEdge(CALLER, CALLEE)),
            List.of(callSiteNode, identityNode),
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, CALLEE, "name");

    // The call site is in the slice, and its contribution is named by the literal rather
    // than by a local, because a constant is not defined anywhere.
    SliceNode constNode =
        result.nodes().stream()
            .filter(n -> CALLER.equals(n.method()))
            .findFirst()
            .orElseThrow(() -> new AssertionError("call site missing from slice"));
    assertEquals("\"PGM0001\"", constNode.localVar());

    SliceEdge edge =
        result.edges().stream()
            .filter(e -> "CONST_PARAM".equals(e.edgeInfo().kind()))
            .findFirst()
            .orElseThrow(() -> new AssertionError("CONST_PARAM edge missing from slice"));
    assertEquals("\"PGM0001\"", edge.edgeInfo().value());
  }

  @Test
  void crossMethodReturnCrossing() {
    String CALLER = "<com.example.Caller: void main()>";
    String CALLEE = "<com.example.Foo: int compute()>";

    DdgNode callSiteNode =
        callNode(CALLER, "cs0", "r2 = staticinvoke <com.example.Foo: int compute()>()", CALLEE);
    DdgNode defNode = node(CALLEE, "s0", "r5 = 42", StmtKind.ASSIGN);
    DdgNode returnNode = node(CALLEE, "s1", "return r5", StmtKind.RETURN);

    List<DdgEdge> edges =
        List.of(
            localEdge(CALLEE, "s0", CALLEE, "s1"),
            // Pre-computed RETURN edge: return node → assign_invoke call site
            new DdgEdge(returnNode.id(), callSiteNode.id(), new ReturnEdge()));

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(CALLER, "Caller", "main", null, List.of()),
                new CalltreeNode(CALLEE, "Foo", "compute", null, List.of())),
            List.of(new CalltreeEdge(CALLER, CALLEE)),
            List.of(callSiteNode, defNode, returnNode),
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, CALLER, "r2");

    assertEquals(3, result.nodes().size());

    boolean hasReturnEdge =
        result.edges().stream().anyMatch(e -> "RETURN".equals(e.edgeInfo().kind()));
    assertTrue(hasReturnEdge, "return edge expected");
  }

  @Test
  void cycleSafetyDoesNotLoopForever() {
    String M = "<com.example.Foo: void bar()>";
    DdgNode identityNode = node(M, "s0", "r0 := @parameter0: int", StmtKind.IDENTITY);
    DdgNode callSiteNode =
        callNode(M, "s1", "r1 = staticinvoke <com.example.Foo: void bar()>(r0)", M);

    List<DdgEdge> edges =
        List.of(
            localEdge(M, "s0", M, "s1"),
            // Pre-computed PARAM edge (recursive call)
            new DdgEdge(identityNode.id(), identityNode.id(), new ParamEdge()));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(M, "Foo", "bar", null, List.of())),
            List.of(new CalltreeEdge(M, M)),
            List.of(identityNode, callSiteNode),
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, M, "r1");
    assertFalse(result.nodes().isEmpty(), "DdgSlice must have nodes");
    assertFalse(result.edges().isEmpty(), "DdgSlice must have edges");
  }

  @Test
  void bareLocalVarMatchesSsaRenamedDefinition() {
    // Jimple SSA renames locals: "exportData#0 = ..." should be matched by bare name "exportData"
    List<DdgNode> nodes =
        List.of(
            node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN),
            node(METHOD, "s1", "x = 1", StmtKind.ASSIGN));
    List<DdgEdge> edges = List.of(localEdge(METHOD, "s1", METHOD, "s0"));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "exportData");

    List<String> stmtIds = result.nodes().stream().map(SliceNode::stmtId).sorted().toList();
    assertEquals(List.of("s0", "s1"), stmtIds, "bare name should match SSA-renamed definition");
  }

  @Test
  void exactSsaNameStillMatches() {
    // Passing the exact SSA name "exportData#0" should still work (backward compat)
    List<DdgNode> nodes = List.of(node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            List.of());

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "exportData#0");

    assertEquals(1, result.nodes().size());
    assertEquals("s0", result.nodes().get(0).stmtId());
  }

  @Test
  void bareNameDoesNotMatchDifferentVariable() {
    // "export" should NOT match "exportData#0"
    List<DdgNode> nodes = List.of(node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            List.of());

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "export");

    assertTrue(result.nodes().isEmpty(), "partial name should not match");
  }

  @Test
  void followsHeapEdgeBackwardToFieldWrite() {
    // MethodA writes field; MethodB reads field; bwd-slice seeds at read, must reach write
    String MA = "<com.example.A: void setCount(int)>";
    String MB = "<com.example.B: int getCount()>";
    String FIELD = "<com.example.A: int count>";

    DdgNode writeNode = node(MA, "w0", "this.<com.example.A: int count> = delta", StmtKind.ASSIGN);
    DdgNode readNode = node(MB, "r0", "$count = this.<com.example.A: int count>", StmtKind.ASSIGN);
    DdgNode defNode = node(MB, "r1", "result = $count", StmtKind.ASSIGN);

    List<DdgEdge> edges =
        List.of(
            heapEdge(MA, "w0", MB, "r0", FIELD), // heap: write -> read
            localEdge(MB, "r0", MB, "r1")); // local: read -> result

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(MA, "A", "setCount", null, List.of()),
                new CalltreeNode(MB, "B", "getCount", null, List.of())),
            List.of(new CalltreeEdge(MA, MB)),
            List.of(writeNode, readNode, defNode),
            edges);

    // Seed at result = $count in MB
    DdgSlice result = new DdgSliceBuilder().build(art, MB, "result");

    // Should reach: r1 (seed), r0 (local upstream), w0 (heap upstream)
    List<String> stmtIds = result.nodes().stream().map(SliceNode::stmtId).sorted().toList();
    assertTrue(stmtIds.contains("w0"), "write node must be in slice: " + stmtIds);
    assertTrue(stmtIds.contains("r0"), "read node must be in slice: " + stmtIds);
    assertTrue(stmtIds.contains("r1"), "seed node must be in slice: " + stmtIds);

    boolean hasHeapEdge = result.edges().stream().anyMatch(e -> "HEAP".equals(e.edgeInfo().kind()));
    assertTrue(hasHeapEdge, "HEAP edge must appear in slice output");
  }
}
