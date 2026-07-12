package org.mojo.tools.bytecode.diagnostics;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Collectors;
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
 */
public class CallTargetRepetitionAnalyzer {

  private static final int TOP_TARGETS_LIMIT = 20;

  private final StmtAnalyzer stmtAnalyzer;

  public CallTargetRepetitionAnalyzer(StmtAnalyzer stmtAnalyzer) {
    this.stmtAnalyzer = stmtAnalyzer;
  }

  public CallTargetRepetitionReport analyze(List<JavaSootClass> entryClasses) {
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
          callCountsByTarget.merge(invoke.getMethodSignature().toString(), 1L, Long::sum);
        }
      }
    }

    List<CallTargetRepetitionReport.TargetCount> topTargets =
        callCountsByTarget.entrySet().stream()
            .sorted(Map.Entry.<String, Long>comparingByValue().reversed())
            .limit(TOP_TARGETS_LIMIT)
            .map(e -> new CallTargetRepetitionReport.TargetCount(e.getKey(), e.getValue()))
            .collect(Collectors.toList());

    return new CallTargetRepetitionReport(
        totalVirtualCallSites, callCountsByTarget.size(), topTargets);
  }
}
