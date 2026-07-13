package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

class CallGraphBuilderTest {

  private final CallGraphBuilder builder = new CallGraphBuilder(null);

  private static final String BRIDGE =
      "<com.example.Dao: java.lang.Object lookup(java.lang.String)>";
  private static final String REAL = "<com.example.Dao: java.lang.String lookup(java.lang.String)>";
  private static final String CALLER = "<com.example.Svc: void process()>";

  @Nested
  class CollapseCallsiteBridges {

    @Test
    void noBridgesReturnsUnchanged() {
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites =
          Map.of(CALLER, Map.of(REAL, List.of(new CallGraphBuilder.CallSiteRef("s0", 42))));
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> result =
          builder.collapseCallsiteBridges(callsites, Set.of(), Map.of());
      assertEquals(callsites, result);
    }

    @Test
    void redirectsBridgeCalleeToRealTarget() {
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites =
          Map.of(CALLER, Map.of(BRIDGE, List.of(new CallGraphBuilder.CallSiteRef("s0", 55))));
      Map<String, List<String>> rawGraph = Map.of(BRIDGE, List.of(BRIDGE, REAL));

      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> result =
          builder.collapseCallsiteBridges(callsites, Set.of(BRIDGE), rawGraph);

      assertTrue(result.containsKey(CALLER));
      assertEquals(
          List.of(new CallGraphBuilder.CallSiteRef("s0", 55)), result.get(CALLER).get(REAL));
      assertFalse(result.get(CALLER).containsKey(BRIDGE));
    }

    @Test
    void removesBridgeCallerEntries() {
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites =
          new LinkedHashMap<>();
      callsites.put(BRIDGE, Map.of(REAL, List.of(new CallGraphBuilder.CallSiteRef("s0", 10))));
      callsites.put(CALLER, Map.of(REAL, List.of(new CallGraphBuilder.CallSiteRef("s0", 42))));

      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> result =
          builder.collapseCallsiteBridges(callsites, Set.of(BRIDGE), Map.of());

      assertFalse(result.containsKey(BRIDGE));
      assertTrue(result.containsKey(CALLER));
    }

    @Test
    void preservesLineNumberFromOriginalCallsite() {
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites =
          Map.of(
              CALLER,
              Map.of(
                  BRIDGE,
                  List.of(new CallGraphBuilder.CallSiteRef("s0", 77)),
                  REAL,
                  List.of(new CallGraphBuilder.CallSiteRef("s1", 77))));
      Map<String, List<String>> rawGraph = Map.of(BRIDGE, List.of(REAL));

      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> result =
          builder.collapseCallsiteBridges(callsites, Set.of(BRIDGE), rawGraph);

      assertEquals(
          List.of(
              new CallGraphBuilder.CallSiteRef("s0", 77),
              new CallGraphBuilder.CallSiteRef("s1", 77)),
          result.get(CALLER).get(REAL));
    }
  }

  @Nested
  class BuildCallGraphIntegration {

    @Test
    void producesNonEmptyGraphForTestFixtures() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      assertFalse(result.graph().isEmpty(), "call graph should have entries");
      assertFalse(result.methodLines().isEmpty(), "method lines should be populated");
    }

    @Test
    void graphContainsExpectedCallerToCalleeEdge() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      String processOrderSig = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
      assertTrue(result.graph().containsKey(processOrderSig), "processOrder should be a caller");
      List<String> callees = result.graph().get(processOrderSig);
      assertTrue(
          callees.stream().anyMatch(c -> c.contains("findById")),
          "processOrder should call findById");
    }

    @Test
    void overloadedMethodResolvesToExactSignature() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      String callerSig = "<com.example.app.OverloadCaller: java.lang.String callStringOverload()>";
      assertTrue(result.graph().containsKey(callerSig), "OverloadCaller should be a caller");
      List<String> callees = result.graph().get(callerSig);

      String stringOverload =
          "<com.example.app.OverloadedService: java.lang.String process(java.lang.String)>";
      String intOverload = "<com.example.app.OverloadedService: java.lang.String process(int)>";

      assertTrue(
          callees.contains(stringOverload), "should resolve to process(String), got: " + callees);
      assertFalse(
          callees.contains(intOverload), "should NOT resolve to process(int), got: " + callees);
    }

    @Test
    void constructorCallProducesEdgeToInit() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // ComplexService has: private final ExceptionService excSvc = new ExceptionService();
      String complexInit = "<com.example.app.ComplexService: void <init>()>";
      String exceptionInit = "<com.example.app.ExceptionService: void <init>()>";
      assertTrue(
          result.graph().containsKey(complexInit), "ComplexService.<init> should be a caller");
      assertTrue(
          result.graph().get(complexInit).contains(exceptionInit),
          "ComplexService.<init> should have edge to ExceptionService.<init>, got: "
              + result.graph().get(complexInit));
    }

    @Test
    void privateMethodCallProducesEdge() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // OrderService.processOrder calls private transform(String)
      String processOrder = "<com.example.app.OrderService: java.lang.String processOrder(int)>";
      String transform =
          "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>";
      assertTrue(result.graph().containsKey(processOrder), "processOrder should be a caller");
      assertTrue(
          result.graph().get(processOrder).contains(transform),
          "processOrder should have edge to private transform, got: "
              + result.graph().get(processOrder));
    }

    @Test
    void superCallProducesEdgeToParentMethod() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      String subDescribe = "<com.example.app.SubService: java.lang.String describe()>";
      String baseDescribe = "<com.example.app.BaseService: java.lang.String describe()>";
      assertTrue(result.graph().containsKey(subDescribe), "SubService.describe should be a caller");
      assertTrue(
          result.graph().get(subDescribe).contains(baseDescribe),
          "SubService.describe should have edge to BaseService.describe via super call, got: "
              + result.graph().get(subDescribe));
    }

    @Test
    void inheritedMethodCallResolvesToParentClass() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // InheritedCallCaller.callInherited() calls ConcreteDaoService.findAll(),
      // but findAll() is only defined on BaseDaoService (not overridden).
      String caller = "<com.example.app.InheritedCallCaller: java.lang.String callInherited()>";
      String inherited = "<com.example.app.BaseDaoService: java.lang.String findAll()>";
      assertTrue(result.graph().containsKey(caller), "InheritedCallCaller should be a caller");
      assertTrue(
          result.graph().get(caller).contains(inherited),
          "callInherited should have edge to BaseDaoService.findAll (inherited), got: "
              + result.graph().get(caller));
    }

    @Test
    void transitiveInterfaceImplementationProducesEdge() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // TransitiveCaller.callViaTopIface() calls TopIface.doWork() via invokeinterface.
      // TransitiveImpl implements SubIface (which extends TopIface), NOT TopIface directly.
      // Phase 2 must walk transitive interface hierarchy to include TransitiveImpl.
      String caller =
          "<com.example.app.TransitiveCaller: java.lang.String"
              + " callViaTopIface(com.example.app.TopIface)>";
      String impl = "<com.example.app.TransitiveImpl: java.lang.String doWork()>";
      assertTrue(result.graph().containsKey(caller), "TransitiveCaller should be a caller");
      assertTrue(
          result.graph().get(caller).contains(impl),
          "callViaTopIface should have edge to TransitiveImpl.doWork (transitive iface), got: "
              + result.graph().get(caller));
    }

    @Test
    void deepTransitiveInterfaceChainProducesEdge() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // DeepImpl implements DeepIface -> SubIface -> TopIface (depth-3 chain).
      // A call via TopIface must still resolve DeepImpl.
      String caller =
          "<com.example.app.TransitiveCaller: java.lang.String"
              + " callViaTopIface(com.example.app.TopIface)>";
      String deepImpl = "<com.example.app.DeepImpl: java.lang.String doWork()>";
      assertTrue(
          result.graph().get(caller).contains(deepImpl),
          "callViaTopIface should reach DeepImpl.doWork (depth-3 chain), got: "
              + result.graph().get(caller));
    }

    @Test
    void transitiveImplAppearsExactlyOnceInCallees() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      // TransitiveImpl implements SubIface -> TopIface.
      // Even though it appears in ifaceToImpls for both SubIface and TopIface, the callee
      // set in Phase 3 is a LinkedHashSet so duplicates are collapsed.
      String caller =
          "<com.example.app.TransitiveCaller: java.lang.String"
              + " callViaTopIface(com.example.app.TopIface)>";
      String impl = "<com.example.app.TransitiveImpl: java.lang.String doWork()>";
      long count = result.graph().get(caller).stream().filter(impl::equals).count();
      assertEquals(1, count, "TransitiveImpl.doWork should appear exactly once in callees");
    }

    @Test
    void methodLinesHaveValidRanges() {
      String classpath = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
      BytecodeTracer tracer = new BytecodeTracer(classpath, List.of("com.example.app"), null);
      CallGraphBuilder cgBuilder = new CallGraphBuilder(tracer);

      CallGraphBuilder.CallGraphResult result = cgBuilder.buildCallGraph();

      for (var entry : result.methodLines().entrySet()) {
        CallGraphBuilder.MethodLineRange range = entry.getValue();
        assertTrue(range.lineStart() > 0, "lineStart should be positive for " + entry.getKey());
        assertTrue(
            range.lineEnd() >= range.lineStart(),
            "lineEnd should be >= lineStart for " + entry.getKey());
      }
    }
  }
}
