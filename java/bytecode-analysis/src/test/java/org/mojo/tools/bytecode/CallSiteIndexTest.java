package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/**
 * Phase A of the backward build: an index of every invoke statement in the project, keyed by the
 * DECLARED type and sub-signature written at the call site -- never by a resolved target. No
 * hierarchy query appears in this phase; that is the whole point of it.
 */
class CallSiteIndexTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String BOX_CALLER_GO =
      "<com.example.app.BwBoxCaller: java.lang.Object go(com.example.app.BwBox)>";
  private static final String STATIC_CALLER_GO =
      "<com.example.app.BwStaticCaller: java.lang.String go()>";
  private static final String SINK_VIA_PRIVATE =
      "<com.example.app.BwSink: java.lang.String viaPrivate()>";
  private static final String LAMBDA_MAKE =
      "<com.example.app.BwLambdaFixture: java.util.function.Supplier make()>";
  private static final String SUPER_CHILD_RUN2 =
      "<com.example.app.BwSuperChild: java.lang.String run2()>";

  private BytecodeTracer tracer() {
    return new BytecodeTracer(CP, List.of("com.example.app"), null);
  }

  private java.util.Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index() {
    BytecodeTracer tracer = tracer();
    return new CallSiteIndex(tracer).build(tracer.getProjectClasses());
  }

  private Set<String> callersFor(String declaredFqcn, String subSignature) {
    return index().entrySet().stream()
        .filter(e -> e.getKey().declaredType().getFullyQualifiedName().equals(declaredFqcn))
        .filter(e -> e.getKey().subSignature().toString().equals(subSignature))
        .flatMap(e -> e.getValue().stream())
        .map(CallSiteIndex.CallSiteEntry::callerSig)
        .collect(Collectors.toSet());
  }

  private Set<InvokeKind> kindsFor(String declaredFqcn, String subSignature) {
    return index().entrySet().stream()
        .filter(e -> e.getKey().declaredType().getFullyQualifiedName().equals(declaredFqcn))
        .filter(e -> e.getKey().subSignature().toString().equals(subSignature))
        .flatMap(e -> e.getValue().stream())
        .map(CallSiteIndex.CallSiteEntry::kind)
        .collect(Collectors.toSet());
  }

  @Test
  void keysOnTheDeclaredTypeWrittenAtTheCallSiteNotTheRuntimeTarget() {
    assertTrue(
        callersFor("com.example.app.BwBox", "java.lang.Object unwrap(java.lang.Object)")
            .contains(BOX_CALLER_GO),
        "the call site says BwBox.unwrap, and that is what it must be keyed by");
    assertFalse(
        callersFor("com.example.app.BwStringBox", "java.lang.String unwrap(java.lang.String)")
            .contains(BOX_CALLER_GO),
        "BwStringBox is where dispatch LANDS -- resolving it here would be doing CHA's job");
  }

  @Test
  void recordsTheInvokeKindOfEachCallSite() {
    assertEquals(
        Set.of(InvokeKind.INTERFACE),
        kindsFor("com.example.app.BwBox", "java.lang.Object unwrap(java.lang.Object)"));
    assertEquals(
        Set.of(InvokeKind.STATIC), kindsFor("com.example.app.BwSink", "java.lang.String stat()"));
    // Under Java 21 nestmates, javac compiles a same-class private-method call as invokevirtual,
    // not invokespecial: JVMS resolves it statically to helper() because no subtype can override
    // a private method. Confirmed on the compiled fixture with `javap -c -p`.
    assertEquals(
        Set.of(InvokeKind.VIRTUAL),
        kindsFor("com.example.app.BwSink", "java.lang.String helper()"));
    assertEquals(
        Set.of(InvokeKind.VIRTUAL), kindsFor("com.example.app.BwChild", "java.lang.String run2()"));
    // The genuine JSpecialInvokeExpr case in the fixture: BwSuperChild.run2()'s `super.run2()`
    // call, keyed by the declaring type of the super call (BwParent), not BwSuperChild.
    assertEquals(
        Set.of(InvokeKind.SPECIAL),
        kindsFor("com.example.app.BwParent", "java.lang.String run2()"));
    assertTrue(
        callersFor("com.example.app.BwParent", "java.lang.String run2()")
            .contains(SUPER_CHILD_RUN2),
        "the super call site is BwSuperChild.run2()");
  }

  @Test
  void carriesStatementIdAndLineForEachCallSite() {
    var entries =
        index().entrySet().stream()
            .filter(
                e ->
                    e.getKey()
                        .declaredType()
                        .getFullyQualifiedName()
                        .equals("com.example.app.BwSink"))
            .filter(e -> e.getKey().subSignature().toString().equals("java.lang.String helper()"))
            .flatMap(e -> e.getValue().stream())
            .filter(entry -> entry.callerSig().equals(SINK_VIA_PRIVATE))
            .toList();

    assertEquals(1, entries.size(), "viaPrivate() calls helper() exactly once");
    var only = entries.get(0);
    assertNotNull(only.stmtId(), "a reachable call site is in a block and so has a statement id");
    assertEquals(
        25,
        only.line(),
        "the call site's source line, read from the same statement the id came from");
  }

  @Test
  void excludesInvokeDynamicBecauseChaResolvesItToNothing() {
    boolean anyFromLambdaFactory =
        index().values().stream()
            .flatMap(List::stream)
            .anyMatch(entry -> entry.callerSig().equals(LAMBDA_MAKE));

    assertFalse(
        anyFromLambdaFactory,
        "make() contains only an invokedynamic; CHA returns Stream.empty() for it, so an entry "
            + "here would invent a caller edge that the forward graph does not have");
  }

  @Test
  void indexesStaticCallSitesUnderTheDeclaringClass() {
    assertEquals(
        Set.of(STATIC_CALLER_GO), callersFor("com.example.app.BwSink", "java.lang.String stat()"));
  }
}
