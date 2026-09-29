package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.artifact.ConstParamEdge;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.HeapEdge;
import org.mojo.tools.bytecode.artifact.LocalEdge;
import org.mojo.tools.bytecode.artifact.ParamEdge;
import org.mojo.tools.bytecode.artifact.ReturnEdge;
import org.mojo.tools.bytecode.artifact.StmtKind;
import org.mojo.tools.bytecode.output.CallTreeEdge;

class InterProcEdgeBuilderTest {

  private final InterProcEdgeBuilder builder = new InterProcEdgeBuilder();

  private static CallTreeEdge call(String from, String to) {
    return new CallTreeEdge(from, to, 0, null);
  }

  private static DdgNode node(String method, String localId, String stmt, StmtKind kind) {
    return new DdgNode(
        method + "#" + localId,
        method,
        localId,
        stmt,
        -1,
        kind,
        Map.of(),
        null,
        null,
        null,
        null,
        "",
        List.of());
  }

  private static DdgNode callNode(
      String method, String localId, String stmt, StmtKind kind, String targetSig) {
    return new DdgNode(
        method + "#" + localId,
        method,
        localId,
        stmt,
        -1,
        kind,
        Map.of("targetMethodSignature", targetSig),
        null,
        null,
        null,
        null,
        "",
        List.of());
  }

  @Test
  void returnEdge_singleCallSingleReturn() {
    String caller = "<com.example.Foo: void bar()>";
    String callee = "<com.example.Baz: int qux()>";

    DdgNode returnNode = node(callee, "return_0", "return 42", StmtKind.RETURN);
    DdgNode assignInvokeNode =
        callNode(caller, "invoke_1", "$i0 = baz.qux()", StmtKind.ASSIGN_INVOKE, callee);

    List<DdgNode> nodes = List.of(returnNode, assignInvokeNode);
    List<CallTreeEdge> calls = List.of(call(caller, callee));

    List<DdgEdge> edges = builder.buildReturnEdges(nodes, calls);

    assertEquals(1, edges.size(), "Should produce 1 RETURN edge");
    DdgEdge edge = edges.get(0);
    assertEquals(returnNode.id(), edge.from(), "Edge should be from RETURN node");
    assertEquals(assignInvokeNode.id(), edge.to(), "Edge should be to ASSIGN_INVOKE node");
    assertInstanceOf(ReturnEdge.class, edge.edgeInfo(), "Edge should be a ReturnEdge");
  }

  @Test
  void returnEdge_voidCallSite_noEdge() {
    String caller = "<com.example.Foo: void bar()>";
    String callee = "<com.example.Baz: void qux()>";

    DdgNode returnNode = node(callee, "return_0", "return", StmtKind.RETURN);
    // INVOKE (not ASSIGN_INVOKE) for void call site
    DdgNode invokeNode = callNode(caller, "invoke_1", "baz.qux()", StmtKind.INVOKE, callee);

    List<DdgNode> nodes = List.of(returnNode, invokeNode);
    List<CallTreeEdge> calls = List.of(call(caller, callee));

    List<DdgEdge> edges = builder.buildReturnEdges(nodes, calls);

    assertEquals(0, edges.size(), "Should not produce RETURN edge for INVOKE (void) call site");
  }

  @Test
  void returnEdge_calleeNotInNodes_noEdge() {
    String caller = "<com.example.Foo: void bar()>";
    String callee = "<com.example.Baz: int qux()>";
    String missingCallee = "<com.example.Missing: int missing()>";

    DdgNode assignInvokeNode =
        callNode(caller, "invoke_1", "$i0 = foo.missing()", StmtKind.ASSIGN_INVOKE, missingCallee);

    List<DdgNode> nodes = List.of(assignInvokeNode);
    List<CallTreeEdge> calls = List.of(call(caller, callee));

    List<DdgEdge> edges = builder.buildReturnEdges(nodes, calls);

    assertEquals(0, edges.size(), "Should not produce RETURN edge when callee has no RETURN nodes");
  }

  @Test
  void returnEdge_multipleReturnPoints() {
    String caller = "<com.example.Foo: void bar()>";
    String callee = "<com.example.Baz: int qux(int)>";

    DdgNode returnNode1 = node(callee, "return_0", "return 42", StmtKind.RETURN);
    DdgNode returnNode2 = node(callee, "return_1", "return -1", StmtKind.RETURN);
    DdgNode assignInvokeNode =
        callNode(caller, "invoke_1", "$i0 = baz.qux(5)", StmtKind.ASSIGN_INVOKE, callee);

    List<DdgNode> nodes = List.of(returnNode1, returnNode2, assignInvokeNode);
    List<CallTreeEdge> calls = List.of(call(caller, callee));

    List<DdgEdge> edges = builder.buildReturnEdges(nodes, calls);

    assertEquals(2, edges.size(), "Should produce 2 RETURN edges for 2 return points");
    assertTrue(
        edges.stream()
            .allMatch(e -> e.from().equals(returnNode1.id()) || e.from().equals(returnNode2.id())),
        "All edges should be from RETURN nodes");
    assertTrue(
        edges.stream().allMatch(e -> e.to().equals(assignInvokeNode.id())),
        "All edges should be to the same ASSIGN_INVOKE node");
  }

  @Test
  void returnEdge_interfaceDispatch_subSignatureMatch() {
    String caller = "<com.example.Caller: void main()>";
    String concreteCallee = "<com.example.JdbcRepo: java.lang.String findById(int)>";
    String interfaceCallee = "<com.example.Repo: java.lang.String findById(int)>";

    DdgNode returnNode = node(concreteCallee, "return_0", "return r0", StmtKind.RETURN);
    DdgNode assignInvokeNode =
        callNode(
            caller,
            "invoke_1",
            "$r0 = interfaceinvoke r1.<com.example.Repo: java.lang.String findById(int)>(i0)",
            StmtKind.ASSIGN_INVOKE,
            interfaceCallee);

    List<DdgNode> nodes = List.of(returnNode, assignInvokeNode);
    List<CallTreeEdge> calls = List.of(call(caller, concreteCallee));

    List<DdgEdge> edges = builder.buildReturnEdges(nodes, calls);

    assertEquals(1, edges.size(), "Should produce RETURN edge via sub-signature match");
    assertEquals(returnNode.id(), edges.get(0).from());
    assertEquals(assignInvokeNode.id(), edges.get(0).to());
    assertInstanceOf(ReturnEdge.class, edges.get(0).edgeInfo());
  }

  // --- Sub-signature extraction ---

  @Test
  void extractSubSignature_simpleMethod() {
    assertEquals(
        "findById(int)",
        builder.extractSubSignature(
            "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>"));
  }

  @Test
  void extractSubSignature_multipleParams() {
    assertEquals(
        "bar(java.lang.String,int)",
        builder.extractSubSignature("<com.example.Foo: void bar(java.lang.String,int)>"));
  }

  @Test
  void extractSubSignature_noParams() {
    assertEquals(
        "toString()",
        builder.extractSubSignature("<java.lang.Object: java.lang.String toString()>"));
  }

  @Test
  void extractSubSignature_interfaceSignature() {
    assertEquals(
        "findById(int)",
        builder.extractSubSignature(
            "<com.example.app.OrderRepository: java.lang.String findById(int)>"));
  }

  // --- Arg parsing ---

  @Test
  void extractArgLocal_singleArg() {
    assertEquals(
        "a",
        builder.extractArgLocal("r2 = virtualinvoke r0.<com.example.Bar: void bar(int)>(a)", 0));
  }

  @Test
  void extractArgLocal_multipleArgs() {
    String stmt = "r2 = virtualinvoke r0.<com.example.Bar: void bar(int,int)>(a, b)";
    assertEquals("a", builder.extractArgLocal(stmt, 0));
    assertEquals("b", builder.extractArgLocal(stmt, 1));
  }

  @Test
  void extractArgLocal_outOfBounds() {
    assertEquals(
        "",
        builder.extractArgLocal("r2 = virtualinvoke r0.<com.example.Bar: void bar(int)>(a)", 5));
  }

  @Test
  void extractArgLocal_noArgs() {
    assertEquals(
        "", builder.extractArgLocal("r2 = staticinvoke <com.example.Foo: int compute()>()", 0));
  }

  @Test
  void extractArgLocal_constantArg() {
    // "null" and numeric literals should still be returned — caller decides whether to skip
    assertEquals(
        "null",
        builder.extractArgLocal(
            "virtualinvoke r0.<com.example.Bar: void bar(java.lang.Object)>(null)", 0));
  }

  // --- Reaching-def lookup ---

  private static final String CALLER = "<com.example.Caller: void main()>";
  private static final String CALLEE = "<com.example.Foo: int compute()>";

  @Test
  void findReachingDef_findsAssignEdge() {
    DdgNode defNode = node(CALLER, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    String result = builder.findReachingDefId(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(defNode.id(), result);
  }

  @Test
  void findReachingDef_identityNode() {
    DdgNode identity = node(CALLER, "p0", "a := @parameter0: int", StmtKind.IDENTITY);
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(identity.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(identity.id(), identity, callSite.id(), callSite);

    String result = builder.findReachingDefId(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(identity.id(), result);
  }

  @Test
  void findReachingDef_noMatchReturnsEmpty() {
    DdgNode defNode = node(CALLER, "s0", "b = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    String result = builder.findReachingDefId(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals("", result);
  }

  @Test
  void findReachingDef_skipsNonLocalEdges() {
    DdgNode defNode = node(CALLER, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(
            callSite.id(),
            List.of(new DdgEdge(defNode.id(), callSite.id(), new HeapEdge("<F: int x>"))));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    String result = builder.findReachingDefId(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals("", result);
  }

  /** Answers a lookup and fails if anything tries to walk it. */
  private static final class LookupOnlyMap extends java.util.AbstractMap<String, List<DdgEdge>> {
    private final Map<String, List<DdgEdge>> backing;

    LookupOnlyMap(Map<String, List<DdgEdge>> backing) {
      this.backing = backing;
    }

    @Override
    public List<DdgEdge> getOrDefault(Object callSiteId, List<DdgEdge> fallback) {
      return backing.getOrDefault(callSiteId, fallback);
    }

    @Override
    public java.util.Set<Entry<String, List<DdgEdge>>> entrySet() {
      throw new AssertionError(
          "findReachingDefId must look the call site up, never walk every edge");
    }
  }

  @Test
  void findReachingDefLooksTheCallSiteUpRatherThanScanningEveryEdge() {
    DdgNode defNode = node(CALLER, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    Map<String, List<DdgEdge>> lookupOnly =
        new LookupOnlyMap(
            Map.of(
                callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge()))));

    assertEquals(
        defNode.id(),
        builder.findReachingDefId(
            callSite.id(), "a", lookupOnly, Map.of(defNode.id(), defNode, callSite.id(), callSite)),
        "the grouped map is an index; a pass that scans it has lost the point of grouping");
  }

  // Review Focus #5: a LOCAL edge whose source node is absent from nodes must be skipped.
  @Test
  void aLocalEdgeWithADanglingSourceIsSkipped() {
    DdgNode callSite =
        callNode(
            CALLER,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute()>(a)",
            StmtKind.ASSIGN_INVOKE,
            CALLEE);
    String absent = CALLER + "#s99";
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(absent, callSite.id(), new LocalEdge())));

    assertEquals(
        "",
        builder.findReachingDefId(
            callSite.id(), "a", edgesByTarget, Map.of(callSite.id(), callSite)),
        "the edge names a node that does not exist, so there is no reaching definition");
  }

  // --- Constant detection ---

  @Test
  void isConstantArg_nullIsConstant() {
    assertTrue(builder.isConstantArg("null"));
  }

  @Test
  void isConstantArg_numericConstants() {
    assertTrue(builder.isConstantArg("0"));
    assertTrue(builder.isConstantArg("42"));
    assertTrue(builder.isConstantArg("-1"));
    assertTrue(builder.isConstantArg("3L"));
    assertTrue(builder.isConstantArg("1.5"));
    assertTrue(builder.isConstantArg("1.5F"));
  }

  @Test
  void isConstantArg_stringLiterals() {
    assertTrue(builder.isConstantArg("\"hello\""));
    assertTrue(builder.isConstantArg("\"\""));
  }

  @Test
  void isConstantArg_booleans() {
    assertTrue(builder.isConstantArg("true"));
    assertTrue(builder.isConstantArg("false"));
  }

  @Test
  void isConstantArg_localVarsAreNotConstants() {
    assertFalse(builder.isConstantArg("r0"));
    assertFalse(builder.isConstantArg("$i0"));
    assertFalse(builder.isConstantArg("value"));
    assertFalse(builder.isConstantArg("value#1"));
  }

  @Test
  void isConstantArg_emptyIsConstant() {
    assertTrue(builder.isConstantArg(""));
  }

  // --- PARAM edges ---

  private static final String CALLER2 = "<com.example.Caller: void main()>";
  private static final String CALLEE2 = "<com.example.Bar: void bar(int)>";

  @Test
  void paramEdge_singleArgWithReachingDef() {
    DdgNode defNode = node(CALLER2, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER2,
            "s1",
            "virtualinvoke r0.<com.example.Bar: void bar(int)>(a)",
            StmtKind.INVOKE,
            CALLEE2);
    DdgNode identity = node(CALLEE2, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);
    List<DdgNode> nodes = List.of(defNode, callSite, identity);
    List<DdgEdge> localEdges = List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(CALLER2, CALLEE2));

    List<DdgEdge> result = builder.buildParamEdges(nodes, localEdges, calls);

    assertEquals(1, result.size());
    DdgEdge edge = result.get(0);
    assertEquals(defNode.id(), edge.from());
    assertEquals(identity.id(), edge.to());
    assertInstanceOf(ParamEdge.class, edge.edgeInfo());
  }

  @Test
  void paramEdge_constantArgEmitsConstParamEdgeFromCallSite() {
    DdgNode callSite =
        callNode(
            CALLER2,
            "s0",
            "virtualinvoke r0.<com.example.Bar: void bar(int)>(null)",
            StmtKind.INVOKE,
            CALLEE2);
    DdgNode identity = node(CALLEE2, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);
    List<DdgNode> nodes = List.of(callSite, identity);
    List<CallTreeEdge> calls = List.of(call(CALLER2, CALLEE2));

    List<DdgEdge> result = builder.buildParamEdges(nodes, List.of(), calls);

    assertEquals(1, result.size());
    DdgEdge edge = result.get(0);
    // A constant has no reaching-def, so the edge starts at the call site itself.
    assertEquals(callSite.id(), edge.from());
    assertEquals(identity.id(), edge.to());
    ConstParamEdge info = assertInstanceOf(ConstParamEdge.class, edge.edgeInfo());
    assertEquals("null", info.value());
  }

  @Test
  void paramEdge_constantArgsCarryTheirLiteralText() {
    String callee = "<com.example.Bar: void link(java.lang.String,int)>";
    DdgNode callSite =
        callNode(
            CALLER2,
            "s0",
            "staticinvoke <com.example.Bar: void link(java.lang.String,int)>(\"PGM0001\", 1300)",
            StmtKind.INVOKE,
            callee);
    DdgNode param0 = node(callee, "p0", "r1 := @parameter0: java.lang.String", StmtKind.IDENTITY);
    DdgNode param1 = node(callee, "p1", "i0 := @parameter1: int", StmtKind.IDENTITY);

    List<DdgNode> nodes = List.of(callSite, param0, param1);
    List<CallTreeEdge> calls = List.of(call(CALLER2, callee));

    List<DdgEdge> result = builder.buildParamEdges(nodes, List.of(), calls);

    assertEquals(2, result.size());
    assertEquals("\"PGM0001\"", constValueTo(result, param0.id()));
    assertEquals("1300", constValueTo(result, param1.id()));
  }

  @Test
  void paramEdge_absentArgStillSkipped() {
    // A parameter index past the end of the call site's argument list is not a constant;
    // isConstantArg treats the empty string as one, so this guards against a bogus edge.
    String callee = "<com.example.Bar: void baz(int,int)>";
    DdgNode callSite =
        callNode(
            CALLER2,
            "s0",
            "virtualinvoke r0.<com.example.Bar: void baz(int,int)>(7)",
            StmtKind.INVOKE,
            callee);
    DdgNode param1 = node(callee, "p1", "r2 := @parameter1: int", StmtKind.IDENTITY);

    List<DdgEdge> result =
        builder.buildParamEdges(
            List.of(callSite, param1), List.of(), List.of(call(CALLER2, callee)));

    assertTrue(result.isEmpty(), "no edge for a parameter with no argument at the call site");
  }

  private static String constValueTo(List<DdgEdge> edges, String toId) {
    return edges.stream()
        .filter(e -> e.to().equals(toId))
        .map(e -> assertInstanceOf(ConstParamEdge.class, e.edgeInfo()).value())
        .findFirst()
        .orElseThrow(() -> new AssertionError("no CONST_PARAM edge to " + toId));
  }

  @Test
  void paramEdge_thisIdentitySkipped() {
    DdgNode defA = node(CALLER2, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER2,
            "s1",
            "virtualinvoke r0.<com.example.Bar: void bar(int)>(a)",
            StmtKind.INVOKE,
            CALLEE2);
    // @this identity node — should be skipped entirely
    DdgNode thisIdentity = node(CALLEE2, "t0", "this := @this: com.example.Bar", StmtKind.IDENTITY);
    DdgNode paramIdentity = node(CALLEE2, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);

    List<DdgNode> nodes = List.of(defA, callSite, thisIdentity, paramIdentity);
    List<DdgEdge> localEdges = List.of(new DdgEdge(defA.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(CALLER2, CALLEE2));

    List<DdgEdge> result = builder.buildParamEdges(nodes, localEdges, calls);

    // Should produce edge to paramIdentity, NOT to thisIdentity
    assertEquals(1, result.size());
    assertEquals(paramIdentity.id(), result.get(0).to());
  }

  @Test
  void paramEdge_multipleArgs() {
    String callee3 = "<com.example.Bar: void baz(int,int)>";
    DdgNode defA = node(CALLER2, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode defB = node(CALLER2, "s1", "b = 2", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            CALLER2,
            "s2",
            "virtualinvoke r0.<com.example.Bar: void baz(int,int)>(a, b)",
            StmtKind.INVOKE,
            callee3);
    DdgNode param0 = node(callee3, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);
    DdgNode param1 = node(callee3, "p1", "r2 := @parameter1: int", StmtKind.IDENTITY);

    List<DdgNode> nodes = List.of(defA, defB, callSite, param0, param1);
    List<DdgEdge> localEdges =
        List.of(
            new DdgEdge(defA.id(), callSite.id(), new LocalEdge()),
            new DdgEdge(defB.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(CALLER2, callee3));

    List<DdgEdge> result = builder.buildParamEdges(nodes, localEdges, calls);

    assertEquals(2, result.size());

    boolean hasParam0Edge =
        result.stream().anyMatch(e -> e.from().equals(defA.id()) && e.to().equals(param0.id()));
    boolean hasParam1Edge =
        result.stream().anyMatch(e -> e.from().equals(defB.id()) && e.to().equals(param1.id()));
    assertTrue(hasParam0Edge, "PARAM edge from defA to param0");
    assertTrue(hasParam1Edge, "PARAM edge from defB to param1");
  }

  @Test
  void paramEdge_noReachingDefSkipped() {
    DdgNode callSite =
        callNode(
            CALLER2,
            "s0",
            "virtualinvoke r0.<com.example.Bar: void bar(int)>(a)",
            StmtKind.INVOKE,
            CALLEE2);
    DdgNode identity = node(CALLEE2, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);
    List<DdgNode> nodes = List.of(callSite, identity);
    List<CallTreeEdge> calls = List.of(call(CALLER2, CALLEE2));

    List<DdgEdge> result = builder.buildParamEdges(nodes, List.of(), calls);

    assertTrue(result.isEmpty(), "no PARAM edge when reaching-def not found");
  }

  @Test
  void paramEdge_interfaceDispatch_subSignatureMatch() {
    String caller = "<com.example.Caller: void main()>";
    String concreteCallee = "<com.example.JdbcRepo: java.lang.String findById(int)>";
    String interfaceCallee = "<com.example.Repo: java.lang.String findById(int)>";

    DdgNode defNode = node(caller, "s0", "i0 = 42", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            caller,
            "s1",
            "$r0 = interfaceinvoke r1.<com.example.Repo: java.lang.String findById(int)>(i0)",
            StmtKind.ASSIGN_INVOKE,
            interfaceCallee);
    DdgNode paramIdentity = node(concreteCallee, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);

    List<DdgNode> nodes = List.of(defNode, callSite, paramIdentity);
    List<DdgEdge> localEdges = List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(caller, concreteCallee));

    List<DdgEdge> result = builder.buildParamEdges(nodes, localEdges, calls);

    assertEquals(1, result.size(), "Should produce PARAM edge via sub-signature match");
    assertEquals(defNode.id(), result.get(0).from());
    assertEquals(paramIdentity.id(), result.get(0).to());
    assertInstanceOf(ParamEdge.class, result.get(0).edgeInfo());
  }

  // --- Top-level build ---

  @Test
  void build_emitsBothParamAndReturnEdges() {
    String caller = "<com.example.Caller: void main()>";
    String callee = "<com.example.Foo: int compute(int)>";

    DdgNode defA = node(caller, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode callSite =
        callNode(
            caller,
            "s1",
            "r2 = staticinvoke <com.example.Foo: int compute(int)>(a)",
            StmtKind.ASSIGN_INVOKE,
            callee);
    DdgNode paramIdentity = node(callee, "p0", "r1 := @parameter0: int", StmtKind.IDENTITY);
    DdgNode retNode = node(callee, "s2", "return r5", StmtKind.RETURN);

    List<DdgNode> nodes = List.of(defA, callSite, paramIdentity, retNode);
    List<DdgEdge> localEdges = List.of(new DdgEdge(defA.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(caller, callee));

    List<DdgEdge> result = builder.build(nodes, localEdges, calls);

    long paramCount = result.stream().filter(e -> e.edgeInfo() instanceof ParamEdge).count();
    long returnCount = result.stream().filter(e -> e.edgeInfo() instanceof ReturnEdge).count();

    assertEquals(1, paramCount, "one PARAM edge expected");
    assertEquals(1, returnCount, "one RETURN edge expected");
  }

  @Test
  void build_noCalls_noEdges() {
    List<DdgNode> nodes = List.of(node(CALLER, "s0", "a = 1", StmtKind.ASSIGN));
    List<DdgEdge> result = builder.build(nodes, List.of(), List.of());
    assertTrue(result.isEmpty());
  }

  // --- Work-count gate: per-method work must not be redone per call edge ---

  /** Counts sub-signature computations. extractSubSignature must stay public and non-final. */
  private static class CountingBuilder extends InterProcEdgeBuilder {
    int subSignatureCalls = 0;

    @Override
    public String extractSubSignature(String methodSignature) {
      subSignatureCalls++;
      return super.extractSubSignature(methodSignature);
    }
  }

  private static String target(int i) {
    return "<com.example.Target" + i + ": int compute" + i + "()>";
  }

  /** One caller with {@code sites} invoke statements, and one RETURN-bearing callee per site. */
  private static List<DdgNode> oneCallerManySites(int sites) {
    List<DdgNode> out = new ArrayList<>();
    for (int i = 0; i < sites; i++) {
      out.add(
          callNode(
              CALLER,
              "s" + i,
              "r" + i + " = staticinvoke " + target(i) + "()",
              StmtKind.ASSIGN_INVOKE,
              target(i)));
      out.add(node(target(i), "r0", "return " + i, StmtKind.RETURN));
    }
    return out;
  }

  private static int subSignatureCalls(int callerSites, int callEdges) {
    CountingBuilder counting = new CountingBuilder();
    List<CallTreeEdge> calls = new ArrayList<>();
    for (int i = 0; i < callEdges; i++) {
      calls.add(call(CALLER, target(i)));
    }
    counting.build(oneCallerManySites(callerSites), List.of(), calls);
    return counting.subSignatureCalls;
  }

  private static int subSignatureCallsForRepeatedPair(int repeats) {
    CountingBuilder counting = new CountingBuilder();
    List<CallTreeEdge> calls = new ArrayList<>();
    for (int i = 0; i < repeats; i++) {
      calls.add(call(CALLER, target(0)));
    }
    counting.build(oneCallerManySites(10), List.of(), calls);
    return counting.subSignatureCalls;
  }

  /**
   * The other axis, and the one the pair dedup is for. calltree emits one call edge per invoke
   * statement, so the same pair arrives k times; if the passes iterate arrivals instead of pairs
   * they do k-squared work. The output set hides that -- the edges come back distinct either way --
   * so counting the work is the only way to see it.
   */
  @Test
  void repeatingOneCallEdgeForOnePairCostsNothingExtra() {
    assertEquals(
        subSignatureCallsForRepeatedPair(1),
        subSignatureCallsForRepeatedPair(10),
        "ten call edges naming one pair must cost what one costs; if they do not, the passes are"
            + " iterating call-tree arrivals rather than distinct pairs");
  }

  /**
   * The invariant: what a call edge costs must not depend on how many statements its caller has.
   * Scanning the caller's nodes per call edge makes the cost proportional to both, so the two
   * deltas diverge; a lookup makes them identical. Stated as an equality rather than a budget,
   * because a budget is a number someone can raise until it passes.
   */
  @Test
  void whatACallEdgeCostsDoesNotDependOnHowManyNodesItsCallerHas() {
    int deltaTenSites = subSignatureCalls(10, 10) - subSignatureCalls(10, 1);
    int deltaFortySites = subSignatureCalls(40, 10) - subSignatureCalls(40, 1);
    assertEquals(
        deltaTenSites,
        deltaFortySites,
        "9 extra call edges cost "
            + deltaTenSites
            + " sub-signature computations in a 10-site caller and "
            + deltaFortySites
            + " in a 40-site caller; a per-call-edge scan of the caller's nodes makes these"
            + " diverge, an index makes them equal");
  }

  // Review Focus #2: INVOKE discards the result, so it is not a RETURN destination.
  @Test
  void aDiscardedReturnValueGetsParamEdgesButNoReturnEdge() {
    String callee = "<com.example.Sink: void accept(int)>";
    DdgNode invoke =
        callNode(CALLER, "s0", "staticinvoke " + callee + "(x)", StmtKind.INVOKE, callee);
    DdgNode def = node(CALLER, "s1", "x = 1", StmtKind.ASSIGN);
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(
            List.of(invoke, def, param, ret),
            List.of(new DdgEdge(def.id(), invoke.id(), new LocalEdge())),
            List.of(call(CALLER, callee)));

    assertEquals(
        List.of(new DdgEdge(def.id(), param.id(), new ParamEdge())),
        edges,
        "an INVOKE site takes a PARAM edge and no RETURN edge");
  }

  // Review Focus #3: sub-signature matching is deliberately loose so interface dispatch resolves.
  // Two callees with the same sub-signature therefore cross-match, and that must not change here.
  @Test
  void twoCalleesSharingASubSignatureBothMatchBothCallSites() {
    String first = "<com.example.A: int find(int)>";
    String second = "<com.example.B: int find(int)>";
    DdgNode toA = callNode(CALLER, "s0", "r0 = a.find(k)", StmtKind.ASSIGN_INVOKE, first);
    DdgNode toB = callNode(CALLER, "s1", "r1 = b.find(k)", StmtKind.ASSIGN_INVOKE, second);
    DdgNode returnA = node(first, "r0", "return 1", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(List.of(toA, toB, returnA), List.of(), List.of(call(CALLER, first)));

    assertEquals(
        List.of(
            new DdgEdge(returnA.id(), toA.id(), new ReturnEdge()),
            new DdgEdge(returnA.id(), toB.id(), new ReturnEdge())),
        edges,
        "A.find and B.find share the sub-signature find(int), so both sites are destinations");
  }

  // --- One edge per fact: k call sites of one pair must not emit k copies ---

  @Test
  void twoCallSitesOfOnePairEmitOneEdgePerFactNotFour() {
    String callee = "<com.example.Foo: int compute(int)>";
    DdgNode firstSite =
        callNode(
            CALLER, "s1", "r1 = staticinvoke " + callee + "(a)", StmtKind.ASSIGN_INVOKE, callee);
    DdgNode secondSite =
        callNode(
            CALLER, "s3", "r3 = staticinvoke " + callee + "(b)", StmtKind.ASSIGN_INVOKE, callee);
    DdgNode defA = node(CALLER, "s0", "a = 1", StmtKind.ASSIGN);
    DdgNode defB = node(CALLER, "s2", "b = 2", StmtKind.ASSIGN);
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return v", StmtKind.RETURN);

    List<DdgEdge> localEdges =
        List.of(
            new DdgEdge(defA.id(), firstSite.id(), new LocalEdge()),
            new DdgEdge(defB.id(), secondSite.id(), new LocalEdge()));
    // calltree emits one edge per invoke statement, so this pair arrives twice.
    List<CallTreeEdge> calls = List.of(call(CALLER, callee), call(CALLER, callee));

    List<DdgEdge> edges =
        builder.build(List.of(firstSite, secondSite, defA, defB, param, ret), localEdges, calls);

    assertEquals(
        List.of(
            new DdgEdge(defA.id(), param.id(), new ParamEdge()),
            new DdgEdge(defB.id(), param.id(), new ParamEdge()),
            new DdgEdge(ret.id(), firstSite.id(), new ReturnEdge()),
            new DdgEdge(ret.id(), secondSite.id(), new ReturnEdge())),
        edges,
        "two call sites give two PARAM and two RETURN edges, each stated once");
  }

  @Test
  void noEdgeIsEmittedTwiceForAPairWithThreeCallSites() {
    String callee = "<com.example.Foo: void log(java.lang.String)>";
    List<DdgNode> nodes = new ArrayList<>();
    for (int i = 0; i < 3; i++) {
      nodes.add(
          callNode(CALLER, "s" + i, "staticinvoke " + callee + "(\"m\")", StmtKind.INVOKE, callee));
    }
    nodes.add(node(callee, "p0", "m := @parameter0: java.lang.String", StmtKind.IDENTITY));
    List<CallTreeEdge> calls =
        List.of(call(CALLER, callee), call(CALLER, callee), call(CALLER, callee));

    List<DdgEdge> edges = builder.build(nodes, List.of(), calls);

    // Asserting the exact list, not "no duplicates": build() returns a set, so a duplicate check
    // here is true by construction and would pass however many times an edge was emitted.
    assertEquals(
        List.of(
            new DdgEdge(CALLER + "#s0", callee + "#p0", new ConstParamEdge("\"m\"")),
            new DdgEdge(CALLER + "#s1", callee + "#p0", new ConstParamEdge("\"m\"")),
            new DdgEdge(CALLER + "#s2", callee + "#p0", new ConstParamEdge("\"m\""))),
        edges,
        "three call sites, one CONST_PARAM edge each, in call-site order");
  }

  // Review Focus #1: calltree says A -> B but no statement in A invokes B's sub-signature.
  @Test
  void aCallEdgeWithNoMatchingInvokeNodeEmitsNothing() {
    String callee = "<com.example.Gone: int vanished(int)>";
    String other = "<com.example.Other: int elsewhere()>";
    DdgNode unrelated =
        callNode(CALLER, "s0", "r0 = staticinvoke " + other + "()", StmtKind.ASSIGN_INVOKE, other);
    DdgNode param = node(callee, "p0", "v := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(callee, "r0", "return v", StmtKind.RETURN);

    assertEquals(
        List.of(),
        builder.build(List.of(unrelated, param, ret), List.of(), List.of(call(CALLER, callee))),
        "the caller holds no call site for this callee, so there is nothing to connect");
  }

  // Review Focus #4: direct recursion -- the pair (m, m) resolves against m's own nodes.
  @Test
  void directRecursionEmitsItsEdgesExactlyOnce() {
    String method = "<com.example.Rec: int recurse(int)>";
    DdgNode site =
        callNode(
            method, "s1", "r1 = staticinvoke " + method + "(n)", StmtKind.ASSIGN_INVOKE, method);
    DdgNode def = node(method, "s0", "n = 1", StmtKind.ASSIGN);
    DdgNode param = node(method, "p0", "k := @parameter0: int", StmtKind.IDENTITY);
    DdgNode ret = node(method, "r0", "return k", StmtKind.RETURN);

    List<DdgEdge> edges =
        builder.build(
            List.of(site, def, param, ret),
            List.of(new DdgEdge(def.id(), site.id(), new LocalEdge())),
            List.of(call(method, method), call(method, method)));

    assertEquals(
        List.of(
            new DdgEdge(def.id(), param.id(), new ParamEdge()),
            new DdgEdge(ret.id(), site.id(), new ReturnEdge())),
        edges,
        "one PARAM and one RETURN edge, although the pair appears twice in calls");
  }

  // Corrupt input, but only the PARAM pass resolves a node by id.
  @Test
  void theReturnPassDoesNotDependOnResolvingNodesById() {
    String callee = "<com.example.Foo: int compute()>";
    DdgNode assignInvoke =
        callNode(
            CALLER, "s0", "r0 = staticinvoke " + callee + "()", StmtKind.ASSIGN_INVOKE, callee);
    DdgNode ret = node(callee, "r0", "return 1", StmtKind.RETURN);
    DdgNode collidingId = node(CALLER, "s0", "a = 1", StmtKind.ASSIGN);

    assertEquals(
        List.of(new DdgEdge(ret.id(), assignInvoke.id(), new ReturnEdge())),
        builder.buildReturnEdges(
            List.of(assignInvoke, ret, collidingId), List.of(call(CALLER, callee))),
        "no node index is read here");
  }
}
