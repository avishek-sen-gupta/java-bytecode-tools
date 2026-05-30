package org.mojo.tools.bytecode;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import sootup.core.graph.BasicBlock;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;

/**
 * Assigns deterministic global stmt IDs for a method using canonical block/stmt traversal order.
 */
public final class StatementIdIndex {

  private final Map<Stmt, String> globalIds;

  private StatementIdIndex(Map<Stmt, String> globalIds) {
    this.globalIds = Collections.unmodifiableMap(globalIds);
  }

  public static StatementIdIndex create(SootMethod method) {
    Body body = method.getBody();
    String methodSignature = method.getSignature().toString();
    Map<Stmt, String> ids = new LinkedHashMap<>();
    int ordinal = 0;
    for (BasicBlock<?> block : body.getStmtGraph().getBlocksSorted()) {
      for (Stmt stmt : block.getStmts()) {
        ids.put(stmt, methodSignature + "#s" + ordinal);
        ordinal++;
      }
    }
    return new StatementIdIndex(ids);
  }

  public Map<Stmt, String> globalIds() {
    return globalIds;
  }

  public String globalId(Stmt stmt) {
    return globalIds.get(stmt);
  }
}
