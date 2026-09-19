package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

/**
 * The inverse of {@code ClassHierarchyAnalysisAlgorithm.resolveCall}, one test per branch. A missed
 * branch returns FEWER callers rather than failing, so every case is asserted as an exact set: an
 * "at least contains" assertion here would pass for a rule that was never implemented.
 *
 * <p>Each expected set below was derived by hand from the fixture hierarchy, and each case names a
 * caller that ONLY the branch under test can produce -- deleting that rule from the resolver must
 * turn the test red.
 */
class BackwardResolverTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private static final String SINK_RECORD =
      "<com.example.app.BwSink: java.lang.String record(java.lang.String)>";
  private static final String SINK_STAT = "<com.example.app.BwSink: java.lang.String stat()>";
  private static final String SINK_HELPER = "<com.example.app.BwSink: java.lang.String helper()>";
  private static final String SINK_VIA_PRIVATE =
      "<com.example.app.BwSink: java.lang.String viaPrivate()>";
  private static final String PARENT_RUN2 = "<com.example.app.BwParent: java.lang.String run2()>";
  private static final String SUPER_CHILD_RUN2 =
      "<com.example.app.BwSuperChild: java.lang.String run2()>";
  private static final String GREETER_GREET =
      "<com.example.app.BwGreeter: java.lang.String greet()>";
  private static final String LEAF_RUN = "<com.example.app.BwLeaf: java.lang.String run()>";
  private static final String DIAMOND_TOP = "<com.example.app.BwDiamond: java.lang.String top()>";
  private static final String BOX_BRIDGE =
      "<com.example.app.BwStringBox: java.lang.Object unwrap(java.lang.Object)>";
  private static final String BOX_TYPED =
      "<com.example.app.BwStringBox: java.lang.String unwrap(java.lang.String)>";
  private static final String TASK_BASE_TASK =
      "<com.example.app.BwTaskBase: java.lang.String task()>";
  private static final String DEFAULT_TAG =
      "<com.example.app.BwDefaultTag: java.lang.String tag()>";
  private static final String LAMBDA_ONLY =
      "<com.example.app.BwLambdaFixture: java.lang.String onlyViaMethodRef()>";

  private final BytecodeTracer tracer = new BytecodeTracer(CP, List.of("com.example.app"), null);

  private BackwardResolver resolver() {
    Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index =
        new CallSiteIndex(tracer).build(tracer.getProjectClasses());
    return new BackwardResolver(tracer.getView(), index);
  }

  private List<CallSiteIndex.CallSiteEntry> entriesFor(String targetSig) {
    return resolver().callersOf(tracer.resolveMethod(targetSig).getSignature());
  }

  private Set<String> callersOf(String targetSig) {
    return entriesFor(targetSig).stream()
        .map(CallSiteIndex.CallSiteEntry::callerSig)
        .collect(Collectors.toSet());
  }

  @Test
  void aVerbatimBranchCallSiteIsFoundOnTheExactKeyOnly() {
    assertEquals(
        Set.of("<com.example.app.BwStaticCaller: java.lang.String go()>"),
        callersOf(SINK_STAT),
        "a static target leaves resolveCall through the verbatim branch, which emits the call "
            + "site's own signature -- so only the exact key can reach it");
  }

  @Test
  void concreteDispatchReachesATargetFromItsOwnClassAndFromInheritingSubtypes() {
    assertEquals(
        Set.of(SINK_VIA_PRIVATE),
        callersOf(SINK_HELPER),
        "under nestmates the same-class private call is a JVirtualInvokeExpr on the exact key, "
            + "resolved by findConcreteMethod to helper() itself");
    assertEquals(
        Set.of(
            "<com.example.app.BwChildCaller: java.lang.String go(com.example.app.BwChild)>",
            SUPER_CHILD_RUN2),
        callersOf(PARENT_RUN2),
        "BwChildCaller.go calls run2() on BwChild, which declares none, so dispatch walks up to "
            + "BwParent; BwSuperChild.run2 reaches it by super, a JSpecialInvokeExpr that takes "
            + "the verbatim branch on the exact key");
  }

  @Test
  void aCallOnASupertypeReachesTheSubtypeThatDeclaresTheImplementation() {
    assertEquals(
        Set.of("<com.example.app.BwBoxCaller: java.lang.Object go(com.example.app.BwBox)>"),
        callersOf(BOX_BRIDGE),
        "the interface call is keyed on BwBox, which declares the erased method abstract; only "
            + "walking up from BwStringBox finds that key");
    assertEquals(
        Set.of(BOX_BRIDGE),
        callersOf(BOX_TYPED),
        "the typed override is called only by its own bridge method");
    assertEquals(
        Set.of("<com.example.app.BwDeepCaller: java.lang.String middle()>"),
        callersOf(LEAF_RUN),
        "BwLeaf.run() is called on BwLeaf directly; no call site is keyed on BwMiddle or BwBase");
    assertEquals(
        Set.of(),
        callersOf(DIAMOND_TOP),
        "nothing in the fixture calls top(), and neither arm of the diamond may invent a caller");
  }

  @Test
  void aDefaultMethodIsReachedThroughASubtypesDirectInterfaceList() {
    assertEquals(
        Set.of(
            "<com.example.app.BwIndirectCaller: java.lang.String "
                + "viaDefaultingSubclass(com.example.app.BwTagBase)>"),
        callersOf(DEFAULT_TAG),
        "the call is keyed on BwTagBase, which has nothing to do with BwDefaultTag; CHA reaches "
            + "the default method only because BwTagSub lists it as a direct interface");
    assertEquals(
        Set.of(),
        callersOf(GREETER_GREET),
        "BwGreeter.greet() is a default method nobody calls, and the rule that collects default "
            + "methods must not manufacture one");
  }

  @Test
  void anInterfaceCallReachesAnImplementationItsSubtypeDoesNotDeclare() {
    assertEquals(
        Set.of(
            "<com.example.app.BwIndirectCaller: java.lang.String "
                + "viaInterface(com.example.app.BwRunnableIface)>"),
        callersOf(TASK_BASE_TASK),
        "BwTaskImpl declares no task(), so it lands in noImplementedMethod and is dispatched a "
            + "second time -- a branch resolveCall takes for JInterfaceInvokeExpr alone");
  }

  @Test
  void invokeDynamicProducesNoCallerAtAll() {
    assertEquals(
        Set.of(),
        callersOf(LAMBDA_ONLY),
        "the only reference is a method ref compiled to invokedynamic, which CHA resolves to "
            + "nothing -- inventing a caller here would make the backward graph disagree with "
            + "the forward one");
  }

  /**
   * No target in this fixture has two branches producing the SAME call-site entry -- probed over
   * all 136 methods it declares -- so there is no duplicate to assert away here. {@code callersOf}
   * accumulates into a set, which would make any such assertion a property of its return type
   * rather than of the rules.
   */
  @Test
  void aTargetCalledFromManyPlacesReportsEveryOneOfThem() {
    List<CallSiteIndex.CallSiteEntry> entries = entriesFor(SINK_RECORD);

    assertEquals(
        Set.of(
            "<com.example.app.BwLeaf: java.lang.String run()>",
            "<com.example.app.BwStringBox: java.lang.String unwrap(java.lang.String)>",
            "<com.example.app.BwRecursive: java.lang.String loop(int)>",
            "<com.example.app.BwDiamond: java.lang.String top()>",
            "<com.example.app.BwGreeter: java.lang.String greet()>",
            "<com.example.app.BwStaticInit: void <clinit>()>",
            "<com.example.app.BwTwoSites: java.lang.String twice(boolean)>",
            PARENT_RUN2),
        entries.stream().map(CallSiteIndex.CallSiteEntry::callerSig).collect(Collectors.toSet()),
        "every method that constructs a BwSink and records through it, and nothing else");
  }
}
