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

  // --- structured operands, as ValueToMap emits them from the AST ---

  private static Map<String, Object> local(String name) {
    return Map.of("kind", "local", "name", name, "type", "int");
  }

  private static Map<String, Object> stringConst(String value) {
    return Map.of("kind", "string_constant", "value", value);
  }

  private static Map<String, Object> intConst(int value) {
    return Map.of("kind", "int_constant", "value", value);
  }

  private static Map<String, Object> nullConst() {
    return Map.of("kind", "null_constant");
  }

  /**
   * An invoke_expr with a receiver and positional args, keyed arg0..argN as the producer keys it.
   */
  private static Map<String, Object> invoke(Map<String, Object>... args) {
    Map<String, Object> m = new java.util.LinkedHashMap<>();
    m.put("base", local("r0"));
    for (int i = 0; i < args.length; i++) m.put("arg" + i, args[i]);
    return m;
  }

  /** A call site carrying a structured invoke, which is what the PARAM pass reads. */
  @SafeVarargs
  private static DdgNode argCallNode(
      String method, String localId, String targetSig, StmtKind kind, Map<String, Object>... args) {
    return new DdgNode(
        method + "#" + localId,
        method,
        localId,
        "<invoke>",
        -1,
        kind,
        Map.of("targetMethodSignature", targetSig),
        null,
        null,
        invoke(args),
        null,
        "",
        List.of());
  }

  /** A callee's {@code @parameterN} identity node, as an AST-derived parameter_ref. */
  private static DdgNode paramNode(String method, String localId, int index, String boundLocal) {
    return new DdgNode(
        method + "#" + localId,
        method,
        localId,
        boundLocal + " := @parameter" + index,
        -1,
        StmtKind.IDENTITY,
        Map.of(),
        local(boundLocal),
        Map.of("kind", "parameter_ref", "index", index, "type", "int"),
        null,
        null,
        boundLocal,
        List.of());
  }

  /** An assignment that defines {@code definedLocal}. */
  private static DdgNode defNode(String method, String localId, String definedLocal) {
    return new DdgNode(
        method + "#" + localId,
        method,
        localId,
        definedLocal + " = 1",
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        local(definedLocal),
        null,
        null,
        null,
        definedLocal,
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

  // --- Argument operands ---

  @Test
  void argOperand_readsPositionalArgsOffTheStructuredInvoke() {
    DdgNode site = argCallNode(CALLER2, "s0", CALLEE2, StmtKind.INVOKE, local("a"), local("b"));

    assertEquals("a", builder.localName(builder.argOperand(site, 0)));
    assertEquals("b", builder.localName(builder.argOperand(site, 1)));
  }

  @Test
  void argOperand_outOfBoundsIsEmpty() {
    DdgNode site = argCallNode(CALLER2, "s0", CALLEE2, StmtKind.INVOKE, local("a"));

    assertEquals(Map.of(), builder.argOperand(site, 5));
  }

  @Test
  void argOperand_noArgsIsEmpty() {
    DdgNode site = argCallNode(CALLER2, "s0", CALLEE2, StmtKind.INVOKE);

    assertEquals(Map.of(), builder.argOperand(site, 0));
  }

  @Test
  void argOperand_aStringLiteralContainingACommaSurvivesWhole() {
    // The defect this replaced: the argument list was split on commas, so this literal was
    // truncated at "PGM and the next argument's operand was lost entirely.
    DdgNode site =
        argCallNode(
            CALLER2, "s0", CALLEE2, StmtKind.INVOKE, stringConst("PGM,001"), intConst(1300));

    assertEquals("\"PGM,001\"", builder.renderConstant(builder.argOperand(site, 0)));
    assertEquals("1300", builder.renderConstant(builder.argOperand(site, 1)));
  }

  @Test
  void parameterIndex_readsTheParameterRefAndRejectsOtherIdentities() {
    assertEquals(2, builder.parameterIndex(paramNode(CALLEE2, "p2", 2, "r3")));
    assertEquals(-1, builder.parameterIndex(defNode(CALLEE2, "s0", "r1")));
  }

  // --- Reaching-def lookup ---

  private static final String CALLER = "<com.example.Caller: void main()>";
  private static final String CALLEE = "<com.example.Foo: int compute()>";

  @Test
  void findReachingDef_findsAssignEdge() {
    DdgNode defNode = defNode(CALLER, "s0", "a");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    List<String> result = builder.findReachingDefIds(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(List.of(defNode.id()), result);
  }

  @Test
  void findReachingDefs_returnsEveryDefinitionThatReachesTheCallSite() {
    DdgNode thenDef = defNode(CALLER, "s0", "a");
    DdgNode elseDef = defNode(CALLER, "s3", "a");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(
            callSite.id(),
            List.of(
                new DdgEdge(thenDef.id(), callSite.id(), new LocalEdge()),
                new DdgEdge(elseDef.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex =
        Map.of(thenDef.id(), thenDef, elseDef.id(), elseDef, callSite.id(), callSite);

    List<String> result = builder.findReachingDefIds(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(List.of(thenDef.id(), elseDef.id()), result);
  }

  @Test
  void findReachingDef_identityNode() {
    DdgNode identity = paramNode(CALLER, "p0", 0, "a");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(identity.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(identity.id(), identity, callSite.id(), callSite);

    List<String> result = builder.findReachingDefIds(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(List.of(identity.id()), result);
  }

  @Test
  void findReachingDefs_noMatchIsEmpty() {
    DdgNode defNode = defNode(CALLER, "s0", "b");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge())));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    List<String> result = builder.findReachingDefIds(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(List.of(), result);
  }

  @Test
  void findReachingDef_skipsNonLocalEdges() {
    DdgNode defNode = defNode(CALLER, "s0", "a");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(
            callSite.id(),
            List.of(new DdgEdge(defNode.id(), callSite.id(), new HeapEdge("<F: int x>"))));
    Map<String, DdgNode> nodeIndex = Map.of(defNode.id(), defNode, callSite.id(), callSite);

    List<String> result = builder.findReachingDefIds(callSite.id(), "a", edgesByTarget, nodeIndex);

    assertEquals(List.of(), result);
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
          "findReachingDefIds must look the call site up, never walk every edge");
    }
  }

  @Test
  void findReachingDefLooksTheCallSiteUpRatherThanScanningEveryEdge() {
    DdgNode defNode = defNode(CALLER, "s0", "a");
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    Map<String, List<DdgEdge>> lookupOnly =
        new LookupOnlyMap(
            Map.of(
                callSite.id(), List.of(new DdgEdge(defNode.id(), callSite.id(), new LocalEdge()))));

    assertEquals(
        List.of(defNode.id()),
        builder.findReachingDefIds(
            callSite.id(), "a", lookupOnly, Map.of(defNode.id(), defNode, callSite.id(), callSite)),
        "the grouped map is an index; a pass that scans it has lost the point of grouping");
  }

  // Review Focus #5: a LOCAL edge whose source node is absent from nodes must be skipped.
  @Test
  void aLocalEdgeWithADanglingSourceIsSkipped() {
    DdgNode callSite = argCallNode(CALLER, "s1", CALLEE, StmtKind.ASSIGN_INVOKE, local("a"));
    String absent = CALLER + "#s99";
    Map<String, List<DdgEdge>> edgesByTarget =
        Map.of(callSite.id(), List.of(new DdgEdge(absent, callSite.id(), new LocalEdge())));

    assertEquals(
        List.of(),
        builder.findReachingDefIds(
            callSite.id(), "a", edgesByTarget, Map.of(callSite.id(), callSite)),
        "the edge names a node that does not exist, so there is no reaching definition");
  }

  // --- Constant detection ---

  @Test
  void isConstantOperand_recognisesEveryConstantKindTheProducerTags() {
    assertTrue(InterProcEdgeBuilder.isConstantOperand(nullConst()));
    assertTrue(InterProcEdgeBuilder.isConstantOperand(intConst(42)));
    assertTrue(InterProcEdgeBuilder.isConstantOperand(stringConst("hello")));
    assertTrue(
        InterProcEdgeBuilder.isConstantOperand(Map.of("kind", "boolean_constant", "value", true)));
    assertTrue(
        InterProcEdgeBuilder.isConstantOperand(Map.of("kind", "long_constant", "value", 3L)));
  }

  @Test
  void isConstantOperand_aLocalIsNotAConstant() {
    assertFalse(InterProcEdgeBuilder.isConstantOperand(local("r0")));
    assertFalse(InterProcEdgeBuilder.isConstantOperand(local("value#1")));
    assertFalse(InterProcEdgeBuilder.isConstantOperand(Map.of()));
  }

  @Test
  void renderConstant_writesTheLiteralAsTheCallSiteWritesIt() {
    assertEquals("null", builder.renderConstant(nullConst()));
    assertEquals("1300", builder.renderConstant(intConst(1300)));
    assertEquals("\"PGM0001\"", builder.renderConstant(stringConst("PGM0001")));
    assertEquals("true", builder.renderConstant(Map.of("kind", "boolean_constant", "value", true)));
  }

  // --- PARAM edges ---

  private static final String CALLER2 = "<com.example.Caller: void main()>";
  private static final String CALLEE2 = "<com.example.Bar: void bar(int)>";

  @Test
  void paramEdge_singleArgWithReachingDef() {
    DdgNode defNode = defNode(CALLER2, "s0", "a");
    DdgNode callSite = argCallNode(CALLER2, "s1", CALLEE2, StmtKind.INVOKE, local("a"));
    DdgNode identity = paramNode(CALLEE2, "p0", 0, "r1");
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
  void paramEdge_anArgWithTwoReachingDefsGetsAParamEdgeFromEach() {
    DdgNode thenDef = defNode(CALLER2, "s0", "a");
    DdgNode elseDef = defNode(CALLER2, "s3", "a");
    DdgNode callSite = argCallNode(CALLER2, "s1", CALLEE2, StmtKind.INVOKE, local("a"));
    DdgNode identity = paramNode(CALLEE2, "p0", 0, "r1");
    List<DdgNode> nodes = List.of(thenDef, elseDef, callSite, identity);
    List<DdgEdge> localEdges =
        List.of(
            new DdgEdge(thenDef.id(), callSite.id(), new LocalEdge()),
            new DdgEdge(elseDef.id(), callSite.id(), new LocalEdge()));
    List<CallTreeEdge> calls = List.of(call(CALLER2, CALLEE2));

    List<DdgEdge> result = builder.buildParamEdges(nodes, localEdges, calls);

    assertEquals(
        List.of(
            new DdgEdge(thenDef.id(), identity.id(), new ParamEdge()),
            new DdgEdge(elseDef.id(), identity.id(), new ParamEdge())),
        result);
  }

  @Test
  void paramEdge_constantArgEmitsConstParamEdgeFromCallSite() {
    DdgNode callSite = argCallNode(CALLER2, "s0", CALLEE2, StmtKind.INVOKE, nullConst());
    DdgNode identity = paramNode(CALLEE2, "p0", 0, "r1");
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
        argCallNode(CALLER2, "s0", callee, StmtKind.INVOKE, stringConst("PGM0001"), intConst(1300));
    DdgNode param0 = paramNode(callee, "p0", 0, "r1");
    DdgNode param1 = paramNode(callee, "p1", 1, "i0");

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
    DdgNode callSite = argCallNode(CALLER2, "s0", callee, StmtKind.INVOKE, intConst(7));
    DdgNode param1 = paramNode(callee, "p1", 1, "r2");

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
    DdgNode defA = defNode(CALLER2, "s0", "a");
    DdgNode callSite = argCallNode(CALLER2, "s1", CALLEE2, StmtKind.INVOKE, local("a"));
    // @this identity node — should be skipped entirely
    DdgNode thisIdentity = node(CALLEE2, "t0", "this := @this: com.example.Bar", StmtKind.IDENTITY);
    DdgNode paramIdentity = paramNode(CALLEE2, "p0", 0, "r1");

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
    DdgNode defA = defNode(CALLER2, "s0", "a");
    DdgNode defB = defNode(CALLER2, "s1", "b");
    DdgNode callSite = argCallNode(CALLER2, "s2", callee3, StmtKind.INVOKE, local("a"), local("b"));
    DdgNode param0 = paramNode(callee3, "p0", 0, "r1");
    DdgNode param1 = paramNode(callee3, "p1", 1, "r2");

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
    DdgNode callSite = argCallNode(CALLER2, "s0", CALLEE2, StmtKind.INVOKE, local("a"));
    DdgNode identity = paramNode(CALLEE2, "p0", 0, "r1");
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

    DdgNode defNode = defNode(caller, "s0", "i0");
    DdgNode callSite =
        argCallNode(caller, "s1", interfaceCallee, StmtKind.ASSIGN_INVOKE, local("i0"));
    DdgNode paramIdentity = paramNode(concreteCallee, "p0", 0, "r1");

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

    DdgNode defA = defNode(caller, "s0", "a");
    DdgNode callSite = argCallNode(caller, "s1", callee, StmtKind.ASSIGN_INVOKE, local("a"));
    DdgNode paramIdentity = paramNode(callee, "p0", 0, "r1");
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
    List<DdgNode> nodes = List.of(defNode(CALLER, "s0", "a"));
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
    DdgNode invoke = argCallNode(CALLER, "s0", callee, StmtKind.INVOKE, local("x"));
    DdgNode def = defNode(CALLER, "s1", "x");
    DdgNode param = paramNode(callee, "p0", 0, "v");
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
    DdgNode toA = argCallNode(CALLER, "s0", first, StmtKind.ASSIGN_INVOKE, local("k"));
    DdgNode toB = argCallNode(CALLER, "s1", second, StmtKind.ASSIGN_INVOKE, local("k"));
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
    DdgNode firstSite = argCallNode(CALLER, "s1", callee, StmtKind.ASSIGN_INVOKE, local("a"));
    DdgNode secondSite = argCallNode(CALLER, "s3", callee, StmtKind.ASSIGN_INVOKE, local("b"));
    DdgNode defA = defNode(CALLER, "s0", "a");
    DdgNode defB = defNode(CALLER, "s2", "b");
    DdgNode param = paramNode(callee, "p0", 0, "v");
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
      nodes.add(argCallNode(CALLER, "s" + i, callee, StmtKind.INVOKE, stringConst("m")));
    }
    nodes.add(paramNode(callee, "p0", 0, "m"));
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
    DdgNode unrelated = argCallNode(CALLER, "s0", other, StmtKind.ASSIGN_INVOKE);
    DdgNode param = paramNode(callee, "p0", 0, "v");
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
    DdgNode site = argCallNode(method, "s1", method, StmtKind.ASSIGN_INVOKE, local("n"));
    DdgNode def = defNode(method, "s0", "n");
    DdgNode param = paramNode(method, "p0", 0, "k");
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
    DdgNode collidingId = defNode(CALLER, "s0", "a");

    assertEquals(
        List.of(new DdgEdge(ret.id(), assignInvoke.id(), new ReturnEdge())),
        builder.buildReturnEdges(
            List.of(assignInvoke, ret, collidingId), List.of(call(CALLER, callee))),
        "no node index is read here");
  }
}
