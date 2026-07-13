package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;

/**
 * cfg-index output must be reproducible.
 *
 * <p>StmtGraph.getNodes() returns an unordered Collection. The CFG-output path used to build its
 * statement list from it, so iteration order varied between runs -- and because downstream code
 * uses that order for source-line de-duplication and block partitioning, the resulting CFGs
 * differed in CONTENT, not merely in order. Measured on a 15,165-method corpus: 793 methods
 * differed between two identical runs, 752 of them in content.
 *
 * <p>getStmts() returns an ordered List. These tests pin that.
 */
class CfgDeterminismTest {

  private BytecodeTracer newTracer() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    return new BytecodeTracer(cp, List.of("com.example.app"), null);
  }

  /** Every method in the fixture, from a freshly-built tracer. */
  private List<SootMethod> methodsOf(BytecodeTracer tracer) {
    List<SootMethod> all = new ArrayList<>();
    tracer
        .getProjectClasses()
        .forEach(c -> c.getMethods().stream().filter(SootMethod::hasBody).forEach(all::add));
    all.sort((a, b) -> a.getSignature().toString().compareTo(b.getSignature().toString()));
    return all;
  }

  /**
   * This test deliberately does NOT compare {@code Stmt.toString()} (raw Jimple text). That text
   * embeds SootUp's synthetic local names (#l0, #l1, ...), which are assigned non-deterministically
   * across independently-built JavaViews -- but which cfg-index never emits. cfg-index's actual
   * output records (CfgBlock/CfgBlockStmt) carry only stmtId + line, never Jimple text. Comparing
   * toString() here would fail for a reason outside cfg-index's output surface and is not a
   * meaningful regression guard. Do not "strengthen" this back into a toString() comparison.
   *
   * <p>Instead, this test pins the property that actually matters: statement ORDER and STRUCTURE,
   * captured via (source line, statement class) pairs -- the same information that feeds
   * cfg-index's block partitioning and de-duplication -- without depending on local-name
   * assignment.
   */
  @Test
  void statementOrderIsStableAcrossIndependentViews() {
    // Two tracers = two independent JavaViews = two independent bytecode parses.
    List<SootMethod> first = methodsOf(newTracer());
    List<SootMethod> second = methodsOf(newTracer());
    assertEquals(first.size(), second.size(), "fixture must expose the same methods to both views");
    assertFalse(first.isEmpty(), "fixture must have methods, else this test proves nothing");

    for (int i = 0; i < first.size(); i++) {
      List<String> a = new ArrayList<>();
      first
          .get(i)
          .getBody()
          .getStmtGraph()
          .getStmts()
          .forEach(
              s ->
                  a.add(
                      s.getPositionInfo().getStmtPosition().getFirstLine()
                          + ":"
                          + s.getClass().getSimpleName()));
      List<String> b = new ArrayList<>();
      second
          .get(i)
          .getBody()
          .getStmtGraph()
          .getStmts()
          .forEach(
              s ->
                  b.add(
                      s.getPositionInfo().getStmtPosition().getFirstLine()
                          + ":"
                          + s.getClass().getSimpleName()));
      assertEquals(a, b, "statement ORDER must be identical for " + first.get(i).getSignature());
    }
  }

  @Test
  void computeCalleesIsStableAcrossIndependentViews() {
    BytecodeTracer t1 = newTracer();
    BytecodeTracer t2 = newTracer();
    for (SootMethod m : methodsOf(t1)) {
      String sig = m.getSignature().toString();
      assertEquals(
          t1.computeCallees(sig),
          t2.computeCallees(sig),
          "callee ORDER must be identical for " + sig);
    }
  }

  /**
   * {@code CallFrame.sourceTrace} is the field that differed in every one of the 793 bad methods:
   * {@link FrameBuilder#buildFrame} feeds {@code stmtAnalyzer.deduplicateToSourceLines(details)}
   * from the statement list, and before this fix that list came from the unordered {@code
   * StmtGraph.getNodes()}. This test builds a {@code CallFrame} from two independently-constructed
   * {@code BytecodeTracer} instances (two independent {@code JavaView}s, i.e. two independent
   * bytecode parses) and pins {@code sourceTrace} -- order included.
   *
   * <p>{@code SourceLine} carries only {@code line}, {@code calls} and {@code branch}, never raw
   * Jimple text, so comparing it directly (rather than {@code CallFrame.stmtDetails}, whose {@code
   * StmtDetail.jimple} field embeds non-deterministic synthetic local names) is safe and pins
   * exactly what cfg-index emits.
   */
  @Test
  void buildFrameSourceTraceIsStableAcrossIndependentViews() {
    BytecodeTracer t1 = newTracer();
    BytecodeTracer t2 = newTracer();
    List<SootMethod> methods = methodsOf(t1);
    assertFalse(methods.isEmpty(), "fixture must have methods, else this test proves nothing");
    for (SootMethod m : methods) {
      String sig = m.getSignature().toString();
      CallFrame f1 = t1.buildFrame(t1.resolveMethod(sig), sig);
      CallFrame f2 = t2.buildFrame(t2.resolveMethod(sig), sig);
      assertEquals(f1.sourceTrace(), f2.sourceTrace(), "sourceTrace must be identical for " + sig);
    }
  }

  /**
   * Same guard as above, for the second of the three fixed call sites: {@link
   * FrameBuilder#buildFlatFrame}.
   */
  @Test
  void buildFlatFrameSourceTraceIsStableAcrossIndependentViews() {
    BytecodeTracer t1 = newTracer();
    BytecodeTracer t2 = newTracer();
    List<SootMethod> methods = methodsOf(t1);
    assertFalse(methods.isEmpty(), "fixture must have methods, else this test proves nothing");
    for (SootMethod m : methods) {
      String sig = m.getSignature().toString();
      CallFrame f1 = t1.buildFlatFrame(t1.resolveMethod(sig), sig);
      CallFrame f2 = t2.buildFlatFrame(t2.resolveMethod(sig), sig);
      assertEquals(f1.sourceTrace(), f2.sourceTrace(), "sourceTrace must be identical for " + sig);
    }
  }

  /**
   * Regression test for the {@code --from-line} nondeterminism bug: {@code
   * AbstractClass.getMethods()} returns an unordered {@code Set}, so {@link
   * MethodResolver#findMethodsContainingLine} used to hand {@code resolveByLine}'s {@code .get(0)}
   * an arbitrary winner whenever two methods of the same class both contained the queried line (a
   * lambda sharing lines with its enclosing method, a constructor sharing lines with field
   * initializers). This pins that {@code resolveByLine} returns the SAME method signature across
   * two independently-constructed {@code BytecodeTracer} instances (two independent {@code
   * JavaView}s), for every line of every fixture method that has at least one line.
   */
  @Test
  void resolveByLineIsStableAcrossIndependentViews() {
    BytecodeTracer t1 = newTracer();
    BytecodeTracer t2 = newTracer();
    StmtAnalyzer stmtAnalyzer = t1.getStmtAnalyzer();
    List<SootMethod> methods = methodsOf(t1);
    assertFalse(methods.isEmpty(), "fixture must have methods, else this test proves nothing");

    int checked = 0;
    for (SootMethod m : methods) {
      String className = m.getDeclaringClassType().getFullyQualifiedName();
      List<Integer> lines =
          m.getBody().getStmtGraph().getStmts().stream()
              .map(stmtAnalyzer::stmtLine)
              .filter(l -> l > 0)
              .distinct()
              .toList();
      for (int line : lines) {
        SootMethod r1 = t1.resolveMethod(className, line);
        SootMethod r2 = t2.resolveMethod(className, line);
        assertEquals(
            r1.getSignature().toString(),
            r2.getSignature().toString(),
            "resolveByLine("
                + className
                + ", "
                + line
                + ") must be stable across independent views");
        checked++;
      }
    }
    assertTrue(
        checked > 0,
        "fixture must expose at least one resolvable line, else this test proves nothing");
  }
}
