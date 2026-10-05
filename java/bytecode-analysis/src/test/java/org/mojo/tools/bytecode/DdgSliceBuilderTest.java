package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.*;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.artifact.*;
import org.mojo.tools.bytecode.output.*;

class DdgSliceBuilderTest {

  private static final String METHOD = "<com.example.Foo: void bar()>";

  // --- helpers ---

  private static Map<String, Object> local(String name) {
    return Map.of("kind", "local", "name", name, "type", "int");
  }

  /** A node that defines nothing the slicer tracks. */
  private static DdgNode node(String methodSig, String localId, String stmt, StmtKind kind) {
    return node(methodSig, localId, stmt, kind, "");
  }

  /** A node that assigns {@code definedLocal}, as the producer records it off the AST. */
  private static DdgNode node(
      String methodSig, String localId, String stmt, StmtKind kind, String definedLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        kind,
        Map.of(),
        definedLocal.isEmpty() ? null : local(definedLocal),
        null,
        null,
        null,
        definedLocal,
        List.of());
  }

  /** "base.&lt;field&gt; = value": assigns a field, so the traced value is the right operand. */
  private static DdgNode fieldWriteNode(
      String methodSig, String localId, String stmt, String valueLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        null,
        local(valueLocal),
        null,
        null,
        "",
        List.of());
  }

  /** "return x": the traced value is the returned operand. */
  private static DdgNode returnNode(String methodSig, String localId, String returnedLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        "return " + returnedLocal,
        -1,
        StmtKind.RETURN,
        Map.of(),
        null,
        null,
        null,
        local(returnedLocal),
        "",
        List.of());
  }

  /** An assign-invoke; {@code assignedLocal} is what the call's result is assigned to. */
  private static DdgNode callNode(
      String methodSig, String localId, String stmt, String targetSig, String assignedLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN_INVOKE,
        Map.of("targetMethodSignature", targetSig),
        assignedLocal.isEmpty() ? null : local(assignedLocal),
        null,
        null,
        null,
        assignedLocal,
        List.of());
  }

  /** An allocation; {@code assignedLocal} is the local the new object is assigned to. */
  private static DdgNode newExprNode(
      String methodSig, String localId, String stmt, String type, String assignedLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        local(assignedLocal),
        Map.of("kind", "new_expr", "type", type),
        null,
        null,
        assignedLocal,
        List.of());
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
        null,
        "",
        List.of());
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

  private static Map<String, Object> stringConst(String value) {
    return Map.of("kind", "string_constant", "value", value);
  }

  /**
   * A statement whose value operand -- {@code returnOp} for a return, else {@code rightOp} -- is
   * set.
   */
  private static DdgNode valueNode(
      String methodSig,
      String localId,
      String stmt,
      StmtKind kind,
      Map<String, Object> valueOperand,
      String definedLocal) {
    boolean isReturn = kind == StmtKind.RETURN;
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        kind,
        Map.of(),
        definedLocal.isEmpty() ? null : local(definedLocal),
        isReturn ? null : valueOperand,
        null,
        isReturn ? valueOperand : null,
        definedLocal,
        List.of());
  }

  /** stmtId -> constant, for exactly the slice nodes that carry one. */
  private static Map<String, Map<String, Object>> constantsByStmtId(DdgSlice slice) {
    return slice.nodes().stream()
        .filter(n -> n.constant() != null)
        .collect(java.util.stream.Collectors.toMap(SliceNode::stmtId, SliceNode::constant));
  }

  // --- tests ---

  @Test
  void aSliceThroughAGetterEndsAtTheReturnedLiteralAndCarriesIt() {
    String CALLER = "<com.example.Caller: void main()>";
    String GETTER = "<com.example.Consts: java.lang.String viaGetter()>";

    DdgNode callSite = callNode(CALLER, "cs0", "$s = staticinvoke " + GETTER + "()", GETTER, "$s");
    DdgNode literalReturn =
        valueNode(GETTER, "s0", "return \"PGM_A\"", StmtKind.RETURN, stringConst("PGM_A"), "");

    Artifact art =
        artifact(
            List.of(),
            List.of(),
            List.of(callSite, literalReturn),
            List.of(new DdgEdge(literalReturn.id(), callSite.id(), new ReturnEdge())));

    DdgSlice result = new DdgSliceBuilder().build(art, CALLER, "$s");

    assertEquals(List.of("cs0", "s0"), result.nodes().stream().map(SliceNode::stmtId).toList());
    assertEquals(Map.of("s0", stringConst("PGM_A")), constantsByStmtId(result));
  }

  @Test
  void aSliceThroughAFieldEndsAtTheWrittenLiteralAndCarriesIt() {
    String INIT = "<com.example.Dto: void <init>()>";
    String GETTER = "<com.example.Dto: java.lang.String getCode()>";
    String FIELD = "<com.example.Dto: java.lang.String code>";

    DdgNode literalWrite =
        valueNode(
            INIT,
            "s3",
            "this.<" + FIELD + "> = \"PGM0042\"",
            StmtKind.ASSIGN,
            stringConst("PGM0042"),
            "");
    DdgNode read = node(GETTER, "s1", "$v = this.<" + FIELD + ">", StmtKind.ASSIGN, "$v");

    Artifact art =
        artifact(
            List.of(),
            List.of(),
            List.of(literalWrite, read),
            List.of(heapEdge(INIT, "s3", GETTER, "s1", FIELD)));

    DdgSlice result = new DdgSliceBuilder().build(art, GETTER, "$v");

    assertEquals(List.of("s1", "s3"), result.nodes().stream().map(SliceNode::stmtId).toList());
    assertEquals(Map.of("s3", stringConst("PGM0042")), constantsByStmtId(result));
  }

  @Test
  void aLocalAssignedALiteralOnEachBranchArmCarriesEachLiteral() {
    DdgNode thenArm =
        valueNode(METHOD, "s0", "code = \"PGM_X\"", StmtKind.ASSIGN, stringConst("PGM_X"), "code");
    DdgNode elseArm =
        valueNode(METHOD, "s3", "code = \"PGM_Y\"", StmtKind.ASSIGN, stringConst("PGM_Y"), "code");
    DdgNode use = valueNode(METHOD, "s4", "r = code", StmtKind.ASSIGN, local("code"), "r");

    Artifact art =
        artifact(
            List.of(),
            List.of(),
            List.of(thenArm, elseArm, use),
            List.of(localEdge(METHOD, "s0", METHOD, "s4"), localEdge(METHOD, "s3", METHOD, "s4")));

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "r");

    assertEquals(
        Map.of("s0", stringConst("PGM_X"), "s3", stringConst("PGM_Y")), constantsByStmtId(result));
  }

  @Test
  void singleMethodArithmeticSlice() {
    // s0: a = 1
    // s1: b = 2
    // s2: $i0 = a + b   <- seed on $i0
    // DDG: s0 --local--> s2, s1 --local--> s2
    List<DdgNode> nodes =
        List.of(
            node(METHOD, "s0", "a = 1", StmtKind.ASSIGN, "a"),
            node(METHOD, "s1", "b = 2", StmtKind.ASSIGN, "b"),
            node(METHOD, "s2", "$i0 = a + b", StmtKind.ASSIGN, "$i0"));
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
    List<DdgNode> nodes = List.of(node(METHOD, "s0", "a = 1", StmtKind.ASSIGN, "a"));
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

    DdgNode defNode = node(CALLER, "s1", "a = 1", StmtKind.ASSIGN, "a");
    DdgNode callSiteNode =
        invokeNode(CALLER, "s2", "virtualinvoke r0.<com.example.Bar: void bar(int)>(a)", CALLEE);
    DdgNode identityNode = node(CALLEE, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY, "r1");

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
        node(CALLEE, "p0", "name := @parameter0: java.lang.String", StmtKind.IDENTITY, "name");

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
        callNode(
            CALLER, "cs0", "r2 = staticinvoke <com.example.Foo: int compute()>()", CALLEE, "r2");
    DdgNode defNode = node(CALLEE, "s0", "r5 = 42", StmtKind.ASSIGN, "r5");
    DdgNode returnNode = returnNode(CALLEE, "s1", "r5");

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
    DdgNode identityNode = node(M, "s0", "r0 := @parameter0: int", StmtKind.IDENTITY, "r0");
    DdgNode callSiteNode =
        callNode(M, "s1", "r1 = staticinvoke <com.example.Foo: void bar()>(r0)", M, "r1");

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
            node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN, "exportData#0"),
            node(METHOD, "s1", "x = 1", StmtKind.ASSIGN, "x"));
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
  void aNonNumericSuffixIsNotAnSsaRenameAndIsNotMatched() {
    // The SSA rule is "name#N". Matching on the '#' alone cannot tell a rename from any other
    // local that merely starts with the seed plus a '#', so the suffix must be digits.
    List<DdgNode> nodes =
        List.of(
            node(METHOD, "s0", "a#b = null", StmtKind.ASSIGN, "a#b"),
            node(METHOD, "s1", "x = 1", StmtKind.ASSIGN, "x"));
    List<DdgEdge> edges = List.of(localEdge(METHOD, "s1", METHOD, "s0"));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            edges);

    DdgSlice result = new DdgSliceBuilder().build(art, METHOD, "a");

    assertEquals(List.of(), result.nodes(), "a#b is not an SSA rename of a");
  }

  @Test
  void aLeadingHashIsPartOfTheNameNotAnSsaSeparator() {
    // SootUp emits synthetics named "#l0". Seeding "l0" must not reach them: the '#' is the first
    // character of the name, not a separator, and the corpus really does contain these.
    List<DdgNode> nodes =
        List.of(
            node(METHOD, "s0", "#l0 = null", StmtKind.ASSIGN, "#l0"),
            node(METHOD, "s1", "x = 1", StmtKind.ASSIGN, "x"));
    List<DdgEdge> edges = List.of(localEdge(METHOD, "s1", METHOD, "s0"));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(METHOD, "Foo", "bar", null, List.of())),
            List.of(),
            nodes,
            edges);

    assertEquals(
        List.of(), new DdgSliceBuilder().build(art, METHOD, "l0").nodes(), "l0 must not match #l0");
    assertEquals(
        List.of("s0", "s1"),
        new DdgSliceBuilder()
            .build(art, METHOD, "#l0").nodes().stream().map(SliceNode::stmtId).sorted().toList(),
        "the synthetic is reachable by its own full name");
  }

  @Test
  void exactSsaNameStillMatches() {
    // Passing the exact SSA name "exportData#0" should still work (backward compat)
    List<DdgNode> nodes =
        List.of(node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN, "exportData#0"));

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
    List<DdgNode> nodes =
        List.of(node(METHOD, "s0", "exportData#0 = null", StmtKind.ASSIGN, "exportData#0"));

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

    DdgNode writeNode =
        fieldWriteNode(MA, "w0", "this.<com.example.A: int count> = delta", "delta");
    DdgNode readNode =
        node(MB, "r0", "$count = this.<com.example.A: int count>", StmtKind.ASSIGN, "$count");
    DdgNode defNode = node(MB, "r1", "result = $count", StmtKind.ASSIGN, "result");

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

  @Test
  void resolveReceiverTypes_findsConcreteAllocationSite() {
    // dto's reaching def, across a PARAM crossing, bottoms out at a "new" -- a single
    // caller, single parameter, single allocation site chain.
    String CALLER = "<com.example.Caller: void main()>";
    String CALLEE = "<com.example.CLink: void cicsLink(com.example.ParentDto)>";

    DdgNode allocNode =
        newExprNode(
            CALLER, "s0", "$stack1 = new com.example.Concrete", "com.example.Concrete", "$stack1");
    DdgNode callSiteNode =
        invokeNode(
            CALLER,
            "s1",
            "staticinvoke <com.example.CLink: void cicsLink(com.example.ParentDto)>($stack1)",
            CALLEE);
    DdgNode identityNode =
        node(CALLEE, "p0", "dto := @parameter0: com.example.ParentDto", StmtKind.IDENTITY, "dto");

    List<DdgEdge> edges =
        List.of(
            localEdge(CALLER, "s0", CALLER, "s1"),
            new DdgEdge(allocNode.id(), identityNode.id(), new ParamEdge()));

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(CALLER, "Caller", "main", null, List.of()),
                new CalltreeNode(CALLEE, "CLink", "cicsLink", null, List.of())),
            List.of(new CalltreeEdge(CALLER, CALLEE)),
            List.of(allocNode, callSiteNode, identityNode),
            edges);

    DdgSliceBuilder.ReceiverResolution resolution =
        new DdgSliceBuilder().resolveReceiverTypes(art, CALLEE, "dto");

    assertEquals(Set.of("com.example.Concrete"), resolution.confirmedTypes());
    assertFalse(resolution.hasUnresolvedGap());
  }

  @Test
  void resolveReceiverTypes_reportsUnresolvedGap_whenNoAllocationSiteFound() {
    // dto's reaching def is a heap/field load -- no allocation site to track it to.
    String M = "<com.example.Foo: void bar()>";
    DdgNode fieldLoadNode =
        node(
            M, "s0", "dto = this.<com.example.Foo: com.example.ParentDto cached>", StmtKind.ASSIGN);

    Artifact art =
        artifact(
            List.of(new CalltreeNode(M, "Foo", "bar", null, List.of())),
            List.of(),
            List.of(fieldLoadNode),
            List.of());

    DdgSliceBuilder.ReceiverResolution resolution =
        new DdgSliceBuilder().resolveReceiverTypes(art, M, "dto");

    assertTrue(resolution.confirmedTypes().isEmpty());
    assertTrue(resolution.hasUnresolvedGap());
  }

  @Test
  void resolveReceiverTypes_unionsAllocationSitesAcrossRealBranches() {
    // Genuine intraprocedural branching: two LOCAL edges converge on the seed, one from
    // each of two distinct allocation sites. Both are legitimately possible -- union them,
    // no unresolved gap, since every path bottoms out at a real "new".
    String M = "<com.example.Foo: void bar()>";
    DdgNode allocA =
        newExprNode(M, "s0", "$a = new com.example.AlphaDto", "com.example.AlphaDto", "$a");
    DdgNode allocB =
        newExprNode(M, "s1", "$b = new com.example.BetaDto", "com.example.BetaDto", "$b");
    DdgNode mergeNode =
        node(M, "s2", "dto = phi($a, $b)", StmtKind.ASSIGN, "dto"); // synthetic merge point

    List<DdgEdge> edges = List.of(localEdge(M, "s0", M, "s2"), localEdge(M, "s1", M, "s2"));

    Artifact art =
        artifact(
            List.of(new CalltreeNode(M, "Foo", "bar", null, List.of())),
            List.of(),
            List.of(allocA, allocB, mergeNode),
            edges);

    DdgSliceBuilder.ReceiverResolution resolution =
        new DdgSliceBuilder().resolveReceiverTypes(art, M, "dto");

    assertEquals(
        Set.of("com.example.AlphaDto", "com.example.BetaDto"), resolution.confirmedTypes());
    assertFalse(resolution.hasUnresolvedGap());
  }

  private static DdgNode interfaceInvokeNode(
      String methodSig,
      String localId,
      String stmt,
      String receiverLocal,
      String receiverType,
      String targetSig,
      String assignedLocal) {
    Map<String, Object> base = Map.of("kind", "local", "name", receiverLocal, "type", receiverType);
    Map<String, Object> invokeExpr =
        Map.of("kind", "interface_invoke_expr", "method", targetSig, "base", base);
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN_INVOKE,
        Map.of("targetMethodSignature", targetSig),
        local(assignedLocal),
        invokeExpr,
        invokeExpr,
        null,
        assignedLocal,
        List.of());
  }

  @Test
  void build_withResolveReceiverTypes_prunesPolymorphicFanOutToConfirmedTarget() {
    // Mirrors the real cicsLink(ParentDto) shape: one interfaceinvoke call site, CHA-fanned-out
    // to two implementors via two ReturnEdges -- but the receiver's own reaching def, in THIS
    // artifact's specific calling context, bottoms out at exactly one allocation site.
    String CALLER = "<com.example.CLink: void cicsLink(com.example.ParentDto)>";
    String CONCRETE_A = "<com.example.ConcreteA: java.lang.String getStrProgramName()>";
    String CONCRETE_B = "<com.example.ConcreteB: java.lang.String getStrProgramName()>";
    String OUTER = "<com.example.Caller: void main()>";

    DdgNode identityNode =
        node(CALLER, "p0", "dto := @parameter0: com.example.ParentDto", StmtKind.IDENTITY, "dto");
    DdgNode callSiteNode =
        interfaceInvokeNode(
            CALLER,
            "s0",
            "strProgramName = interfaceinvoke dto.<com.example.ParentDto: java.lang.String"
                + " getStrProgramName()>()",
            "dto",
            "com.example.ParentDto",
            CONCRETE_A,
            "strProgramName");
    DdgNode returnA = returnNode(CONCRETE_A, "r0", "$stackA");
    DdgNode returnB = returnNode(CONCRETE_B, "r0", "$stackB");
    DdgNode allocNode =
        newExprNode(OUTER, "o0", "$c = new com.example.ConcreteA", "com.example.ConcreteA", "$c");

    List<DdgEdge> edges =
        List.of(
            new DdgEdge(allocNode.id(), identityNode.id(), new ParamEdge()),
            new DdgEdge(returnA.id(), callSiteNode.id(), new ReturnEdge()),
            new DdgEdge(returnB.id(), callSiteNode.id(), new ReturnEdge()));

    Artifact art =
        artifact(
            List.of(
                new CalltreeNode(CALLER, "CLink", "cicsLink", null, List.of()),
                new CalltreeNode(CONCRETE_A, "ConcreteA", "getStrProgramName", null, List.of()),
                new CalltreeNode(CONCRETE_B, "ConcreteB", "getStrProgramName", null, List.of()),
                new CalltreeNode(OUTER, "Caller", "main", null, List.of())),
            List.of(new CalltreeEdge(CALLER, CONCRETE_A), new CalltreeEdge(CALLER, CONCRETE_B)),
            List.of(identityNode, callSiteNode, returnA, returnB, allocNode),
            edges);

    DdgSlice unresolved = new DdgSliceBuilder().build(art, CALLER, "strProgramName");
    List<String> unresolvedMethods =
        unresolved.nodes().stream().map(SliceNode::method).sorted().toList();
    assertEquals(
        List.of(CALLER, CONCRETE_A, CONCRETE_B),
        unresolvedMethods,
        "default behaviour (flag off) must be unchanged: both implementors present");

    DdgSlice resolved = new DdgSliceBuilder().build(art, CALLER, "strProgramName", true);
    List<String> resolvedMethods =
        resolved.nodes().stream().map(SliceNode::method).sorted().toList();
    assertEquals(
        List.of(CALLER, CONCRETE_A),
        resolvedMethods,
        "with resolution on, only the confirmed implementor's return node survives");

    SliceNode callSiteResult =
        resolved.nodes().stream().filter(n -> CALLER.equals(n.method())).findFirst().orElseThrow();
    assertEquals("confirmed", callSiteResult.dispatchConfidence());
  }
}
