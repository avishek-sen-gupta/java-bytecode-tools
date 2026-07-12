package org.mojo.tools.bytecode.diagnostics;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.StmtAnalyzer;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.expr.JInterfaceInvokeExpr;
import sootup.core.jimple.common.expr.JVirtualInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.java.core.JavaSootClass;

/**
 * One-off diagnostic (not part of buildcg itself): measures how much repetition exists across
 * virtual/interface call-site targets in a codebase. This validates whether memoizing SootUp CHA's
 * resolveAllCallTargets by target MethodSignature (a level above what CachingTypeHierarchy already
 * caches) would be worth the cost of reimplementing part of SootUp's private algorithm — only
 * worthwhile if many call sites share the same target method signature.
 *
 * <p>Usage: java -cp &lt;classpath&gt;
 * org.mojo.tools.bytecode.diagnostics.CallTargetRepetitionAnalysis &lt;target-classpath&gt;
 * [prefix1,prefix2,...]
 */
public final class CallTargetRepetitionAnalysis {

  public static void main(String[] args) {
    if (args.length < 1) {
      System.err.println("usage: CallTargetRepetitionAnalysis <classpath> [prefix1,prefix2,...]");
      System.exit(2);
    }
    String classpath = args[0];
    List<String> prefixes = args.length > 1 ? List.of(args[1].split(",")) : List.of();

    BytecodeTracer tracer = new BytecodeTracer(classpath, prefixes, null);
    List<JavaSootClass> entryClasses = tracer.getProjectClasses();
    StmtAnalyzer stmtAnalyzer = tracer.getStmtAnalyzer();

    Map<String, Long> callCountsByTarget = new HashMap<>();
    long totalVirtualCallSites = 0;

    for (JavaSootClass cls : entryClasses) {
      for (SootMethod method : cls.getMethods()) {
        if (!method.hasBody() || method.isAbstract()) continue;
        for (Stmt stmt : method.getBody().getStmtGraph().getNodes()) {
          Optional<AbstractInvokeExpr> invokeOpt = stmtAnalyzer.extractInvoke(stmt);
          if (invokeOpt.isEmpty()) continue;
          AbstractInvokeExpr invoke = invokeOpt.get();
          if (!(invoke instanceof JVirtualInvokeExpr)
              && !(invoke instanceof JInterfaceInvokeExpr)) {
            continue;
          }
          totalVirtualCallSites++;
          String targetSig = invoke.getMethodSignature().toString();
          callCountsByTarget.merge(targetSig, 1L, Long::sum);
        }
      }
    }

    long distinctTargets = callCountsByTarget.size();
    System.out.printf("Total virtual/interface call sites: %d%n", totalVirtualCallSites);
    System.out.printf("Distinct target method signatures:  %d%n", distinctTargets);
    System.out.printf(
        "Repetition ratio (call sites / distinct targets): %.2fx%n",
        distinctTargets == 0 ? 0.0 : (double) totalVirtualCallSites / distinctTargets);

    System.out.println();
    System.out.println("Top 20 most-repeated call targets:");
    callCountsByTarget.entrySet().stream()
        .sorted(Map.Entry.<String, Long>comparingByValue().reversed())
        .limit(20)
        .forEach(e -> System.out.printf("  %6d  %s%n", e.getValue(), e.getKey()));
  }
}
