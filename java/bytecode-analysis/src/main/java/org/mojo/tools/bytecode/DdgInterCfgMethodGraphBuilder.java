package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.LocalEdge;
import org.mojo.tools.bytecode.artifact.StmtKind;
import org.mojo.tools.bytecode.artifact.ValueToMap;
import sootup.analysis.intraprocedural.reachingdefs.ReachingDefs;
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
              returnOp));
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
