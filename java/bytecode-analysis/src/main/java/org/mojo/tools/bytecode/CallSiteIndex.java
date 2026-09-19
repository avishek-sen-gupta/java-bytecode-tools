package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.expr.JDynamicInvokeExpr;
import sootup.core.jimple.common.expr.JInterfaceInvokeExpr;
import sootup.core.jimple.common.expr.JSpecialInvokeExpr;
import sootup.core.jimple.common.expr.JStaticInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSubSignature;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;

/**
 * Phase A of the backward build: every invoke statement in the project, keyed by the DECLARED type
 * and sub-signature written at the call site.
 *
 * <p>No hierarchy query appears here, and that is the entire reason this class exists. CHA's cost
 * is dominated by {@code subtypesOf(declaredType)} once per call site, over subtype sets that are
 * library-rooted and enormous. Indexing by what the bytecode literally says defers every hierarchy
 * question to the backward resolver, which asks them rooted at the target instead.
 *
 * <p>{@code JDynamicInvokeExpr} is DROPPED, not recorded: {@code
 * ClassHierarchyAnalysisAlgorithm.resolveCall} returns {@code Stream.empty()} for it, so keeping it
 * would manufacture a caller edge the forward graph does not have.
 */
public class CallSiteIndex {

  private static final Logger log = LoggerFactory.getLogger(CallSiteIndex.class);
  private static final int PARALLELISM = Runtime.getRuntime().availableProcessors() * 2;

  private final StmtAnalyzer stmtAnalyzer;

  public CallSiteIndex(BytecodeTracer tracer) {
    this.stmtAnalyzer = tracer.getStmtAnalyzer();
  }

  /** The declared receiver type and sub-signature as written at the call site. */
  public record IndexKey(ClassType declaredType, MethodSubSignature subSignature) {}

  /**
   * One call site. {@code stmtId} is absent when the statement is in no basic block (unreachable),
   * {@code line} when it has no source position -- the same two independent absences {@link
   * CallGraphBuilder.CallSiteRef} models, and for the same reason.
   */
  public record CallSiteEntry(String callerSig, String stmtId, Integer line, InvokeKind kind) {}

  public Map<IndexKey, List<CallSiteEntry>> build(List<JavaSootClass> projectClasses) {
    long startMs = System.currentTimeMillis();
    Map<IndexKey, List<CallSiteEntry>> index = new ConcurrentHashMap<>();

    ForkJoinPool pool = new ForkJoinPool(PARALLELISM);
    try {
      pool.submit(() -> projectClasses.parallelStream().forEach(cls -> indexClass(cls, index)))
          .join();
    } finally {
      pool.shutdown();
    }

    log.info(
        "[buildcg-to] Call-site index: {} keys over {} classes in {}",
        index.size(),
        projectClasses.size(),
        String.format("%.1fs", (System.currentTimeMillis() - startMs) / 1000.0));
    return Map.copyOf(index);
  }

  private void indexClass(JavaSootClass cls, Map<IndexKey, List<CallSiteEntry>> index) {
    cls.getMethods().stream().filter(SootMethod::hasBody).forEach(m -> indexMethod(m, index));
  }

  private void indexMethod(SootMethod method, Map<IndexKey, List<CallSiteEntry>> index) {
    String callerSig = method.getSignature().toString();
    StatementIdIndex ids = StatementIdIndex.create(method);
    method
        .getBody()
        .getStmtGraph()
        .getNodes()
        .forEach(stmt -> indexStmt(stmt, callerSig, ids, index));
  }

  private void indexStmt(
      Stmt stmt, String callerSig, StatementIdIndex ids, Map<IndexKey, List<CallSiteEntry>> index) {
    AbstractInvokeExpr invoke = stmtAnalyzer.extractInvoke(stmt).orElse(null);
    if (invoke == null || invoke instanceof JDynamicInvokeExpr) return;

    var sig = invoke.getMethodSignature();
    IndexKey key = new IndexKey(sig.getDeclClassType(), sig.getSubSignature());
    int line = stmtAnalyzer.stmtLine(stmt);
    CallSiteEntry entry =
        new CallSiteEntry(callerSig, ids.globalId(stmt), line > 0 ? line : null, kindOf(invoke));

    index.computeIfAbsent(key, k -> Collections.synchronizedList(new ArrayList<>())).add(entry);
  }

  private InvokeKind kindOf(AbstractInvokeExpr invoke) {
    if (invoke instanceof JStaticInvokeExpr) return InvokeKind.STATIC;
    if (invoke instanceof JSpecialInvokeExpr) return InvokeKind.SPECIAL;
    if (invoke instanceof JInterfaceInvokeExpr) return InvokeKind.INTERFACE;
    return InvokeKind.VIRTUAL;
  }
}
