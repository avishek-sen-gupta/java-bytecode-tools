package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.source.tree.EnhancedForLoopTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.TryTree;
import com.sun.source.util.TreePath;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class CallResolverTest {
  private DeclarationIndex index;
  private SignatureNamer namer;
  private CallResolver resolver;

  @BeforeAll
  void compile() {
    AttributedSources sources = new FixtureCompiler().compile("calls");
    namer = new SignatureNamer(sources);
    index = new DeclarationIndex(sources, namer);
    resolver = new CallResolver(sources, namer, new HierarchyIndex(sources, namer));
  }

  private TreePath body(String root) {
    Declaration d = index.root(root);
    return new TreePath(d.path(), ((MethodTree) d.path().getLeaf()).getBody());
  }

  private TreePath firstStatement(String root) {
    TreePath body = body(root);
    return new TreePath(
        body, ((com.sun.source.tree.BlockTree) body.getLeaf()).getStatements().get(0));
  }

  private List<ResolvedCall> calls(String root) {
    return resolver.callsIn(body(root), Set.of());
  }

  private List<String> targets(ResolvedCall call) {
    return call.targets().stream().map(MethodSignature::value).toList();
  }

  private ResolvedCall only(String root) {
    List<ResolvedCall> calls = calls(root);
    assertEquals(1, calls.size(), calls.toString());
    return calls.get(0);
  }

  @Test
  void interfaceCallDispatchesToEverySourceImplementor() {
    ResolvedCall call = only("demo.Calls#shapes");

    assertEquals(CallKind.INVOKE, call.kind());
    assertEquals("<demo.Shape: double area()>", call.staticTarget().value());
    assertEquals(
        List.of("<demo.Circle: double area()>", "<demo.Square: double area()>"), targets(call));
  }

  @Test
  void inheritedDefaultMethodIsATarget() {
    assertEquals(
        List.of("<demo.Circle: java.lang.String name()>", "<demo.Shape: java.lang.String name()>"),
        targets(only("demo.Calls#names")));
  }

  @Test
  void typeVariableReceiverDispatchesOnItsBound() {
    assertEquals(
        List.of("<demo.Circle: double area()>", "<demo.Square: double area()>"),
        targets(only("demo.Calls#bounded")));
  }

  @Test
  void overloadsVarargsAndPrivatesBindStatically() {
    List<ResolvedCall> calls = calls("demo.Calls#overloads");

    assertEquals(
        List.of(
            "<demo.Calls: void s(int)>",
            "<demo.Calls: void s(long)>",
            "<demo.Calls: void v(java.lang.String[])>",
            "<demo.Calls: void p()>"),
        calls.stream().map(c -> c.staticTarget().value()).toList());
    assertTrue(calls.stream().allMatch(c -> c.targets().equals(List.of(c.staticTarget()))));
  }

  @Test
  void unqualifiedCallDispatchesFromTheEnclosingClass() {
    assertEquals(
        List.of("<demo.Dog: java.lang.String sound()>"), targets(only("demo.Animal#greet")));
  }

  @Test
  void finalClassSuperCallAndLibraryReceiverRules() {
    assertEquals(List.of("<demo.Leaf: void f()>"), targets(only("demo.Calls#leaf")));
    assertEquals(
        List.of("<demo.Calls: double shapes(demo.Shape)>"), targets(only("demo.Sub#shapes")));
    assertEquals(
        List.of("<java.util.List: boolean add(java.lang.Object)>"),
        targets(only("demo.Calls#library")));
    assertEquals(
        List.of(
            "<java.lang.Iterable: java.util.Iterator iterator()>",
            "<demo.Box: java.util.Iterator iterator()>"),
        targets(only("demo.Calls#iter")));
  }

  @Test
  void constructorsAreNewCalls() {
    List<ResolvedCall> calls = calls("demo.Calls#creation");

    assertEquals(
        List.of(CallKind.NEW, CallKind.NEW), calls.stream().map(ResolvedCall::kind).toList());
    assertEquals(
        List.of("<java.util.ArrayList: void <init>()>", "<demo.Square: void <init>()>"),
        calls.stream().map(c -> c.staticTarget().value()).toList());
  }

  @Test
  void lambdaBodiesAreSkippedAndReferencesRecorded() {
    List<ResolvedCall> calls = calls("demo.Calls#deferred");

    assertEquals(
        List.of(CallKind.INVOKE, CallKind.REFERENCE, CallKind.INVOKE),
        calls.stream().map(ResolvedCall::kind).toList());
    assertEquals(
        "<java.lang.Iterable: void forEach(java.util.function.Consumer)>",
        calls.get(0).staticTarget().value());
    assertTrue(calls.get(0).deferredArgument() && calls.get(2).deferredArgument());
    assertEquals(
        "<java.io.PrintStream: void println(java.lang.String)>",
        calls.get(1).staticTarget().value());
    assertFalse(calls.stream().anyMatch(c -> c.staticTarget().value().contains("void s(int)")));
  }

  @Test
  void enhancedForAndTryWithResourcesHaveImplicitCalls() {
    TreePath loop = firstStatement("demo.Calls#loop");
    TreePath iterable = new TreePath(loop, ((EnhancedForLoopTree) loop.getLeaf()).getExpression());
    TreePath attempt = firstStatement("demo.Calls#resource");
    TreePath resource = new TreePath(attempt, ((TryTree) attempt.getLeaf()).getResources().get(0));

    List<ResolvedCall> iteration = resolver.iteratorCalls(iterable);
    ResolvedCall close = resolver.closeCall(resource);

    assertEquals(
        List.of(
            "<demo.Box: java.util.Iterator iterator()>",
            "<java.util.Iterator: boolean hasNext()>",
            "<java.util.Iterator: java.lang.Object next()>"),
        iteration.stream().map(c -> c.staticTarget().value()).toList());
    assertTrue(iteration.stream().allMatch(c -> c.kind() == CallKind.IMPLICIT));
    assertEquals(List.of("<demo.Box: java.util.Iterator iterator()>"), targets(iteration.get(0)));
    assertEquals(CallKind.IMPLICIT, close.kind());
    assertEquals(List.of("<demo.Box: void close()>"), targets(close));
  }

  @Test
  void implicitCallsOnIntersectionBoundsResolveThroughTheBound() {
    TreePath loop = firstStatement("demo.Calls#boundedLoop");
    TreePath iterable = new TreePath(loop, ((EnhancedForLoopTree) loop.getLeaf()).getExpression());
    TreePath attempt = firstStatement("demo.Calls#boundedResource");
    TreePath resource = new TreePath(attempt, ((TryTree) attempt.getLeaf()).getResources().get(0));

    assertEquals(
        List.of(
            "<java.lang.Iterable: java.util.Iterator iterator()>",
            "<java.util.Iterator: boolean hasNext()>",
            "<java.util.Iterator: java.lang.Object next()>"),
        resolver.iteratorCalls(iterable).stream().map(c -> c.staticTarget().value()).toList());
    assertEquals(
        "<java.lang.AutoCloseable: void close()>",
        resolver.closeCall(resource).staticTarget().value());
  }

  @Test
  void declaredExceptionsAreCarried() {
    assertEquals(
        List.of("java.io.IOException"),
        only("demo.Calls#callsIo").thrownTypes().stream().map(namer::typeName).toList());
  }
}
