package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.callgraph.InstantiateClassValueVisitor;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.expr.JDynamicInvokeExpr;
import sootup.core.jimple.common.expr.JInterfaceInvokeExpr;
import sootup.core.jimple.common.expr.JSpecialInvokeExpr;
import sootup.core.jimple.common.expr.JStaticInvokeExpr;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.stmt.InvokableStmt;
import sootup.core.jimple.common.stmt.JAssignStmt;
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
  private final MethodSubSignature classInitialiserSubSignature;

  public CallSiteIndex(BytecodeTracer tracer) {
    this.stmtAnalyzer = tracer.getStmtAnalyzer();
    this.classInitialiserSubSignature =
        tracer
            .getView()
            .getIdentifierFactory()
            .getStaticInitializerSignature(
                tracer.getView().getIdentifierFactory().getClassType("java.lang.Object"))
            .getSubSignature();
  }

  /** The declared receiver type and sub-signature as written at the call site. */
  public record IndexKey(ClassType declaredType, MethodSubSignature subSignature) {}

  /**
   * One call site. {@code stmtId} is absent when the statement is in no basic block (unreachable),
   * {@code line} when it has no source position -- the same two independent absences {@link
   * CallGraphBuilder.CallSiteRef} models, and for the same reason.
   */
  public record CallSiteEntry(String callerSig, String stmtId, Integer line, EdgeKind kind) {}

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
    // Stateful, and this pass is parallel -- one visitor per method, never shared.
    InstantiateClassValueVisitor instantiations = new InstantiateClassValueVisitor();
    method
        .getBody()
        .getStmtGraph()
        .getNodes()
        .forEach(stmt -> indexStmt(stmt, callerSig, ids, instantiations, index));
  }

  private void indexStmt(
      Stmt stmt,
      String callerSig,
      StatementIdIndex ids,
      InstantiateClassValueVisitor instantiations,
      Map<IndexKey, List<CallSiteEntry>> index) {
    indexInvoke(stmt, callerSig, ids, index);
    indexClassInitialisation(stmt, callerSig, ids, instantiations, index);
  }

  private void indexInvoke(
      Stmt stmt, String callerSig, StatementIdIndex ids, Map<IndexKey, List<CallSiteEntry>> index) {
    AbstractInvokeExpr invoke = stmtAnalyzer.extractInvoke(stmt).orElse(null);
    if (invoke == null || invoke instanceof JDynamicInvokeExpr) return;

    var sig = invoke.getMethodSignature();
    record(
        new IndexKey(sig.getDeclClassType(), sig.getSubSignature()),
        stmt,
        callerSig,
        ids,
        kindOf(invoke),
        index);
  }

  /**
   * The edges {@code AbstractCallGraphAlgorithm.resolveAllStaticInitializerCalls} draws, inverted
   * into rows keyed by the class whose initialiser runs.
   *
   * <p>The key is the class the STATEMENT names, never the {@code <clinit>} of its superclasses,
   * even though SootUp draws an edge to each of those too. Writing those rows here would mean
   * walking the superclass chain during the scan -- a hierarchy query per statement, which is
   * exactly the cost this index exists to avoid. {@link BackwardResolver} does the walk once per
   * target instead, looking up the target's class and its subclasses.
   *
   * <p>The order of the three cases, and the {@code !equals} guards between them, mirror SootUp's
   * own: one statement draws at most one initialisation edge per class, so a static call on the
   * same class whose field it reads does not produce two.
   */
  private void indexClassInitialisation(
      Stmt stmt,
      String callerSig,
      StatementIdIndex ids,
      InstantiateClassValueVisitor instantiations,
      Map<IndexKey, List<CallSiteEntry>> index) {
    if (!stmt.isInvokableStmt()) return;
    InvokableStmt invokable = stmt.asInvokableStmt();

    ClassType fromFieldRef = null;
    if (invokable.containsFieldRef() && invokable.getFieldRef() instanceof JStaticFieldRef) {
      fromFieldRef = invokable.getFieldRef().getFieldSignature().getDeclClassType();
      recordInitialisation(fromFieldRef, stmt, callerSig, ids, EdgeKind.STATIC_FIELD_REF, index);
    }

    if (invokable.containsInvokeExpr()) {
      AbstractInvokeExpr invoke = invokable.getInvokeExpr().orElse(null);
      if (invoke == null) return;
      if (invoke instanceof JStaticInvokeExpr) {
        ClassType declaring = invoke.getMethodSignature().getDeclClassType();
        if (!declaring.equals(fromFieldRef)) {
          recordInitialisation(declaring, stmt, callerSig, ids, EdgeKind.STATIC_INVOKE_INIT, index);
        }
      }
      return;
    }

    if (!(invokable instanceof JAssignStmt)) return;
    instantiations.init();
    ((JAssignStmt) invokable).getRightOp().accept(instantiations);
    ClassType instantiated = instantiations.getResult();
    if (instantiated != null && !instantiated.equals(fromFieldRef)) {
      recordInitialisation(instantiated, stmt, callerSig, ids, EdgeKind.INSTANTIATION, index);
    }
  }

  private void recordInitialisation(
      ClassType initialised,
      Stmt stmt,
      String callerSig,
      StatementIdIndex ids,
      EdgeKind kind,
      Map<IndexKey, List<CallSiteEntry>> index) {
    record(
        new IndexKey(initialised, classInitialiserSubSignature), stmt, callerSig, ids, kind, index);
  }

  private void record(
      IndexKey key,
      Stmt stmt,
      String callerSig,
      StatementIdIndex ids,
      EdgeKind kind,
      Map<IndexKey, List<CallSiteEntry>> index) {
    int line = stmtAnalyzer.stmtLine(stmt);
    CallSiteEntry entry =
        new CallSiteEntry(callerSig, ids.globalId(stmt), line > 0 ? line : null, kind);
    index.computeIfAbsent(key, k -> Collections.synchronizedList(new ArrayList<>())).add(entry);
  }

  private EdgeKind kindOf(AbstractInvokeExpr invoke) {
    if (invoke instanceof JStaticInvokeExpr) return EdgeKind.STATIC;
    if (invoke instanceof JSpecialInvokeExpr) return EdgeKind.SPECIAL;
    if (invoke instanceof JInterfaceInvokeExpr) return EdgeKind.INTERFACE;
    return EdgeKind.VIRTUAL;
  }
}
