package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.expr.JDynamicInvokeExpr;
import sootup.core.jimple.common.expr.JSpecialInvokeExpr;
import sootup.core.jimple.common.expr.JStaticInvokeExpr;
import sootup.core.jimple.common.expr.JVirtualInvokeExpr;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;

/**
 * The backward-slice fixture must CONTAIN each construct the inverse rule is meant to catch. A
 * fixture agrees with whatever shape was written into it; if a case silently disappears, the
 * inverse rule for it goes untested and its absence reads as a pass.
 */
class BackwardFixtureShapeTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  @Test
  void fixtureContainsEveryConstructTheInverseRuleMustHandle() {
    var classes =
        tracer().getProjectClasses().stream()
            .collect(Collectors.toMap(c -> c.getType().getFullyQualifiedName(), c -> c));

    var stringBox = classes.get("com.example.app.BwStringBox");
    assertNotNull(stringBox, "BwStringBox must be on the fixture classpath");
    assertTrue(
        stringBox.getMethods().stream().anyMatch(m -> MethodModifier.isBridge(m.getModifiers())),
        "the generic override must produce a bridge method");

    var greeter = classes.get("com.example.app.BwGreeter");
    assertNotNull(greeter, "BwGreeter must be on the fixture classpath");
    assertTrue(
        greeter.getMethods().stream().anyMatch(m -> m.getName().equals("greet") && !m.isAbstract()),
        "BwGreeter.greet must be a non-abstract default method");

    var middle = classes.get("com.example.app.BwMiddle");
    assertNotNull(middle, "BwMiddle must be on the fixture classpath");
    assertEquals(
        Set.of(),
        middle.getMethods().stream()
            .map(m -> m.getName())
            .filter(n -> n.equals("run"))
            .collect(Collectors.toSet()),
        "BwMiddle must declare no run(): the abstract middle is the point of it");

    var child = classes.get("com.example.app.BwChild");
    assertNotNull(child, "BwChild must be on the fixture classpath");
    assertTrue(
        child.getMethods().stream().noneMatch(m -> m.getName().equals("run2")),
        "BwChild must inherit run2() rather than declare it");

    var diamond = classes.get("com.example.app.BwDiamond");
    assertNotNull(diamond, "BwDiamond must be on the fixture classpath");
    assertEquals(
        2, diamond.getInterfaces().size(), "BwDiamond must implement both arms of the diamond");
  }

  @Test
  void fixtureContainsEveryInvokeKindTheInverseRuleMustHandle() {
    var sa = new StmtAnalyzer();
    var classes =
        tracer().getProjectClasses().stream()
            .collect(Collectors.toMap(c -> c.getType().getFullyQualifiedName(), c -> c));

    var sink = classes.get("com.example.app.BwSink");
    assertNotNull(sink, "BwSink must be on the fixture classpath");
    var viaPrivate =
        sink.getMethods().stream().filter(m -> m.getName().equals("viaPrivate")).findFirst();
    assertTrue(viaPrivate.isPresent(), "BwSink.viaPrivate must be declared");
    // javac (nestmates, Java 11+) compiles a same-class call to a private instance method as
    // invokevirtual, not invokespecial: JVMS resolves it statically to the private method because
    // no subtype can override it. Confirmed on this fixture with javap; JSpecialInvokeExpr is
    // reserved here for the super call below.
    assertTrue(
        invokesIn(sa, viaPrivate.get()).stream()
            .anyMatch(
                inv ->
                    inv instanceof JVirtualInvokeExpr
                        && inv.getMethodSignature().getName().equals("helper")),
        "BwSink.viaPrivate must reach the private helper() through a JVirtualInvokeExpr");

    var superChild = classes.get("com.example.app.BwSuperChild");
    assertNotNull(superChild, "BwSuperChild must be on the fixture classpath");
    var run2 = superChild.getMethods().stream().filter(m -> m.getName().equals("run2")).findFirst();
    assertTrue(run2.isPresent(), "BwSuperChild.run2 must be declared");
    assertTrue(
        invokesIn(sa, run2.get()).stream()
            .anyMatch(
                inv ->
                    inv instanceof JSpecialInvokeExpr
                        && inv.getMethodSignature().getName().equals("run2")),
        "BwSuperChild.run2 must call super.run2() through a JSpecialInvokeExpr");

    var staticCaller = classes.get("com.example.app.BwStaticCaller");
    assertNotNull(staticCaller, "BwStaticCaller must be on the fixture classpath");
    var go = staticCaller.getMethods().stream().filter(m -> m.getName().equals("go")).findFirst();
    assertTrue(go.isPresent(), "BwStaticCaller.go must be declared");
    assertTrue(
        invokesIn(sa, go.get()).stream()
            .anyMatch(
                inv ->
                    inv instanceof JStaticInvokeExpr
                        && inv.getMethodSignature().getName().equals("stat")),
        "BwStaticCaller.go must call BwSink.stat() through a JStaticInvokeExpr");

    var lambdaFixture = classes.get("com.example.app.BwLambdaFixture");
    assertNotNull(lambdaFixture, "BwLambdaFixture must be on the fixture classpath");
    var make =
        lambdaFixture.getMethods().stream().filter(m -> m.getName().equals("make")).findFirst();
    assertTrue(make.isPresent(), "BwLambdaFixture.make must be declared");
    assertTrue(
        invokesIn(sa, make.get()).stream().anyMatch(inv -> inv instanceof JDynamicInvokeExpr),
        "BwLambdaFixture.make must produce a JDynamicInvokeExpr (method reference)");
    assertTrue(
        lambdaFixture.getMethods().stream()
            .flatMap(m -> invokesIn(sa, m).stream())
            .filter(inv -> !(inv instanceof JDynamicInvokeExpr))
            .noneMatch(inv -> inv.getMethodSignature().getName().equals("onlyViaMethodRef")),
        "onlyViaMethodRef must never be called directly: it is reachable only via invokedynamic");

    var recursive = classes.get("com.example.app.BwRecursive");
    assertNotNull(recursive, "BwRecursive must be on the fixture classpath");
    var loop = recursive.getMethods().stream().filter(m -> m.getName().equals("loop")).findFirst();
    assertTrue(loop.isPresent(), "BwRecursive.loop must be declared");
    assertTrue(
        invokesIn(sa, loop.get()).stream()
            .anyMatch(
                inv ->
                    inv.getMethodSignature()
                            .getDeclClassType()
                            .getFullyQualifiedName()
                            .equals("com.example.app.BwRecursive")
                        && inv.getMethodSignature().getName().equals("loop")),
        "BwRecursive.loop must call itself recursively");
  }

  @Test
  void fixtureContainsTheTwoConstructsOnlyAnIndirectBranchCanReach() {
    var classes =
        tracer().getProjectClasses().stream()
            .collect(Collectors.toMap(c -> c.getType().getFullyQualifiedName(), c -> c));

    var taskImpl = classes.get("com.example.app.BwTaskImpl");
    assertNotNull(taskImpl, "BwTaskImpl must be on the fixture classpath");
    assertTrue(
        taskImpl.getMethods().stream().noneMatch(m -> m.getName().equals("task")),
        "BwTaskImpl must satisfy the interface with an inherited method it does not declare");
    assertEquals(
        Set.of("com.example.app.BwRunnableIface"),
        taskImpl.getInterfaces().stream()
            .map(t -> t.getFullyQualifiedName())
            .collect(Collectors.toSet()),
        "BwTaskImpl must implement BwRunnableIface directly");

    var tagSub = classes.get("com.example.app.BwTagSub");
    assertNotNull(tagSub, "BwTagSub must be on the fixture classpath");
    assertTrue(
        tagSub.getMethods().stream().noneMatch(m -> m.getName().equals("tag")),
        "BwTagSub must declare no tag(): the superclass method wins over the interface default");
    assertEquals(
        Set.of("com.example.app.BwDefaultTag"),
        tagSub.getInterfaces().stream()
            .map(t -> t.getFullyQualifiedName())
            .collect(Collectors.toSet()),
        "BwDefaultTag must be a DIRECT interface of BwTagSub: that is what CHA reads");

    var sa = new StmtAnalyzer();
    var caller = classes.get("com.example.app.BwIndirectCaller");
    assertNotNull(caller, "BwIndirectCaller must be on the fixture classpath");
    assertEquals(
        Set.of(
            "com.example.app.BwRunnableIface#JInterfaceInvokeExpr",
            "com.example.app.BwTagBase#JVirtualInvokeExpr"),
        caller.getMethods().stream()
            .filter(m -> !m.getName().equals("<init>"))
            .flatMap(m -> invokesIn(sa, m).stream())
            .map(
                inv ->
                    inv.getMethodSignature().getDeclClassType().getFullyQualifiedName()
                        + "#"
                        + inv.getClass().getSimpleName())
            .collect(Collectors.toSet()),
        "the two call sites must be keyed on the supertypes, one interface and one virtual");
  }

  private List<AbstractInvokeExpr> invokesIn(StmtAnalyzer sa, SootMethod m) {
    return m.getBody().getStmtGraph().getNodes().stream()
        .map(sa::extractInvoke)
        .flatMap(Optional::stream)
        .collect(Collectors.toList());
  }
}
