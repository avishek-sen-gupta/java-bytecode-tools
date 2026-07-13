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

  @Test
  void frameSourceTraceIsStableAcrossIndependentViews() {
    // The field that differed in every one of the 793 bad methods.
    BytecodeTracer t1 = newTracer();
    BytecodeTracer t2 = newTracer();
    ForwardTracer f1 = new ForwardTracer(t1);
    ForwardTracer f2 = new ForwardTracer(t2);
    for (SootMethod m : methodsOf(t1)) {
      String sig = m.getSignature().toString();
      assertEquals(
          f1.buildBlockTrace(t1.resolveMethod(sig)).blocks().toString(),
          f2.buildBlockTrace(t2.resolveMethod(sig)).blocks().toString(),
          "block trace must be identical for " + sig);
    }
  }
}
