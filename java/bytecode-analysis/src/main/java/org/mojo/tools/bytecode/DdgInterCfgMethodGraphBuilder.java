package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.LocalEdge;
import org.mojo.tools.bytecode.artifact.StmtKind;
import org.mojo.tools.bytecode.artifact.ValueToMap;
import sootup.analysis.intraprocedural.reachingdefs.ReachingDefs;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.AbstractInstanceInvokeExpr;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.ref.JArrayRef;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.jimple.common.stmt.JIdentityStmt;
import sootup.core.jimple.common.stmt.JInvokeStmt;
import sootup.core.jimple.common.stmt.JReturnStmt;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;

public class DdgInterCfgMethodGraphBuilder {

  private final StmtAnalyzer stmtAnalyzer;

  public DdgInterCfgMethodGraphBuilder(StmtAnalyzer stmtAnalyzer) {
    this.stmtAnalyzer = stmtAnalyzer;
  }

  public record MethodDdgPayload(List<DdgNode> nodes, List<DdgEdge> edges) {}

  public MethodDdgPayload build(SootMethod method, String methodSig) {
    List<Stmt> stmts = new ArrayList<>(method.getBody().getStmtGraph().getNodes());

    Map<Stmt, String> stmtToLocalId = new HashMap<>();
    for (int i = 0; i < stmts.size(); i++) {
      stmtToLocalId.put(stmts.get(i), "s" + i);
    }

    List<DdgNode> nodes = new ArrayList<>();
    for (Stmt stmt : stmts) {
      String localId = stmtToLocalId.get(stmt);
      String compoundId = methodSig + "#" + localId;
      String stmtText = stmt.toString();
      StmtKind kind = classifyStmt(stmt);
      Map<String, String> call = extractCallInfo(stmt);
      int line = stmtAnalyzer.stmtLine(stmt);
      Map<String, Object> leftOp = extractLeftOp(stmt);
      Map<String, Object> rightOp = extractRightOp(stmt);
      Map<String, Object> invokeExpr = extractInvokeExpr(stmt);
      Map<String, Object> returnOp = extractReturnOp(stmt);
      String definedLocal = definedLocal(stmt);
      List<String> baseOnlyLocals = baseOnlyLocals(stmt);
      nodes.add(
          new DdgNode(
              compoundId,
              methodSig,
              localId,
              stmtText,
              line,
              kind,
              call,
              leftOp,
              rightOp,
              invokeExpr,
              returnOp,
              definedLocal,
              baseOnlyLocals));
    }

    List<DdgEdge> edges = buildDdgEdges(method.getBody(), stmtToLocalId, methodSig);

    return new MethodDdgPayload(nodes, edges);
  }

  private StmtKind classifyStmt(Stmt stmt) {
    if (stmt instanceof JIdentityStmt) return StmtKind.IDENTITY;
    if (stmt instanceof JReturnStmt) return StmtKind.RETURN;
    if (stmt instanceof JAssignStmt assign && assign.containsInvokeExpr())
      return StmtKind.ASSIGN_INVOKE;
    if (stmt instanceof JInvokeStmt) return StmtKind.INVOKE;
    return StmtKind.ASSIGN;
  }

  private Map<String, String> extractCallInfo(Stmt stmt) {
    return stmtAnalyzer
        .extractInvoke(stmt)
        .map(invoke -> Map.of("targetMethodSignature", invoke.getMethodSignature().toString()))
        .orElse(Map.of());
  }

  /** The local this statement assigns, straight off the AST. "" when it assigns none. */
  private String definedLocal(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign && assign.getLeftOp() instanceof Local local)
      return local.getName();
    if (stmt instanceof JIdentityStmt identity && identity.getLeftOp() instanceof Local local)
      return local.getName();
    return "";
  }

  /**
   * Locals used solely as a base or receiver.
   *
   * <p>The subtraction at the end is the point: in {@code $x = virtualinvoke $a.foo($a)} the local
   * {@code $a} is receiver AND argument, so it carries value and must not be listed. A staticinvoke
   * has arguments but no base, so it contributes nothing.
   */
  private List<String> baseOnlyLocals(Stmt stmt) {
    Set<String> bases = new LinkedHashSet<>();
    Set<String> values = new LinkedHashSet<>();

    AbstractInvokeExpr invoke = invokeExprOf(stmt);
    if (invoke != null) {
      if (invoke instanceof AbstractInstanceInvokeExpr instance
          && instance.getBase() instanceof Local base) {
        bases.add(base.getName());
      }
      for (int i = 0; i < invoke.getArgCount(); i++) {
        if (invoke.getArg(i) instanceof Local arg) values.add(arg.getName());
      }
    }

    if (stmt instanceof JAssignStmt assign) {
      addRefBase(assign.getLeftOp(), bases);
      addRefBase(assign.getRightOp(), bases);
      if (assign.getRightOp() instanceof Local rhs) values.add(rhs.getName());
    }

    bases.removeAll(values);
    return List.copyOf(bases);
  }

  private void addRefBase(Value value, Set<String> bases) {
    if (value instanceof JInstanceFieldRef ref && ref.getBase() instanceof Local local)
      bases.add(local.getName());
    if (value instanceof JArrayRef ref && ref.getBase() instanceof Local local)
      bases.add(local.getName());
  }

  private AbstractInvokeExpr invokeExprOf(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign && assign.containsInvokeExpr())
      return assign.getInvokeExpr().orElse(null);
    if (stmt instanceof JInvokeStmt invoke) return invoke.getInvokeExpr().orElse(null);
    return null;
  }

  private Map<String, Object> extractLeftOp(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign) return ValueToMap.convert(assign.getLeftOp());
    if (stmt instanceof JIdentityStmt identity) return ValueToMap.convert(identity.getLeftOp());
    return null;
  }

  private Map<String, Object> extractRightOp(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign) return ValueToMap.convert(assign.getRightOp());
    if (stmt instanceof JIdentityStmt identity) return ValueToMap.convert(identity.getRightOp());
    return null;
  }

  private Map<String, Object> extractInvokeExpr(Stmt stmt) {
    if (stmt instanceof JAssignStmt assign && assign.containsInvokeExpr())
      return assign.getInvokeExpr().map(ValueToMap::convert).orElse(null);
    if (stmt instanceof JInvokeStmt invoke)
      return invoke.getInvokeExpr().map(ValueToMap::convert).orElse(null);
    return null;
  }

  private Map<String, Object> extractReturnOp(Stmt stmt) {
    if (stmt instanceof JReturnStmt ret) return ValueToMap.convert(ret.getOp());
    return null;
  }

  private List<DdgEdge> buildDdgEdges(
      Body body, Map<Stmt, String> stmtToLocalId, String methodSig) {
    ReachingDefs rd = new ReachingDefs(body.getStmtGraph());
    Map<Stmt, List<Stmt>> defsByUse = rd.getReachingDefs();
    List<DdgEdge> edges = new ArrayList<>();
    for (var entry : defsByUse.entrySet()) {
      String toLocalId = stmtToLocalId.get(entry.getKey());
      if (toLocalId == null) continue;
      String toId = methodSig + "#" + toLocalId;
      for (Stmt defStmt : entry.getValue()) {
        String fromLocalId = stmtToLocalId.get(defStmt);
        if (fromLocalId == null) continue;
        String fromId = methodSig + "#" + fromLocalId;
        edges.add(new DdgEdge(fromId, toId, new LocalEdge()));
      }
    }
    return edges;
  }
}
