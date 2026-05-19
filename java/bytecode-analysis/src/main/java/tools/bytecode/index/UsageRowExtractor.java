package tools.bytecode.index;

import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.function.Consumer;
import sootup.core.graph.BasicBlock;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.basic.Immediate;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.*;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.stmt.*;
import sootup.core.model.SootMethod;
import tools.bytecode.StatementIdIndex;
import tools.bytecode.StmtAnalyzer;

public class UsageRowExtractor {

  private final StmtAnalyzer stmtAnalyzer = new StmtAnalyzer();

  /** Columns: id, stmt_id, method_sig, invoke_kind, target_sig */
  public List<List<String>> invocationRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          Optional<AbstractInvokeExpr> inv = stmtAnalyzer.extractInvoke(stmt);
          inv.ifPresent(
              expr ->
                  rows.add(
                      List.of(
                          UUID.randomUUID().toString(),
                          idIndex.globalId(stmt),
                          sig,
                          invokeKind(expr),
                          expr.getMethodSignature().toString())));
        });
    return rows;
  }

  /** Columns: id, stmt_id, position, arg_local, arg_type */
  public List<List<String>> invocationArgRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          Optional<AbstractInvokeExpr> inv = stmtAnalyzer.extractInvoke(stmt);
          inv.ifPresent(
              expr -> {
                List<Immediate> args = expr.getArgs();
                for (int i = 0; i < args.size(); i++) {
                  Immediate arg = args.get(i);
                  rows.add(
                      List.of(
                          UUID.randomUUID().toString(),
                          idIndex.globalId(stmt),
                          String.valueOf(i),
                          arg.toString(),
                          arg.getType().toString()));
                }
              });
        });
    return rows;
  }

  /** Columns: id, stmt_id, method_sig, field_sig, base_local */
  public List<List<String>> fieldReadRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          if (stmt instanceof JAssignStmt assignStmt) {
            Value rhs = assignStmt.getRightOp();
            if (rhs instanceof JInstanceFieldRef ref) {
              rows.add(
                  List.of(
                      UUID.randomUUID().toString(),
                      idIndex.globalId(stmt),
                      sig,
                      ref.getFieldSignature().toString(),
                      ref.getBase().toString()));
            }
          }
        });
    return rows;
  }

  /** Columns: id, stmt_id, method_sig, field_sig, base_local, rhs_local */
  public List<List<String>> fieldWriteRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          if (stmt instanceof JAssignStmt assignStmt) {
            Value lhs = assignStmt.getLeftOp();
            if (lhs instanceof JInstanceFieldRef ref) {
              rows.add(
                  List.of(
                      UUID.randomUUID().toString(),
                      idIndex.globalId(stmt),
                      sig,
                      ref.getFieldSignature().toString(),
                      ref.getBase().toString(),
                      assignStmt.getRightOp().toString()));
            }
          }
        });
    return rows;
  }

  /** Columns: id, stmt_id, method_sig, field_sig */
  public List<List<String>> staticFieldReadRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          if (stmt instanceof JAssignStmt assignStmt) {
            Value rhs = assignStmt.getRightOp();
            if (rhs instanceof JStaticFieldRef ref) {
              rows.add(
                  List.of(
                      UUID.randomUUID().toString(),
                      idIndex.globalId(stmt),
                      sig,
                      ref.getFieldSignature().toString()));
            }
          }
        });
    return rows;
  }

  /** Columns: id, stmt_id, method_sig, field_sig, rhs_local */
  public List<List<String>> staticFieldWriteRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    StatementIdIndex idIndex = StatementIdIndex.create(method);
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    forEachStmt(
        method,
        stmt -> {
          if (stmt instanceof JAssignStmt assignStmt) {
            Value lhs = assignStmt.getLeftOp();
            if (lhs instanceof JStaticFieldRef ref) {
              rows.add(
                  List.of(
                      UUID.randomUUID().toString(),
                      idIndex.globalId(stmt),
                      sig,
                      ref.getFieldSignature().toString(),
                      assignStmt.getRightOp().toString()));
            }
          }
        });
    return rows;
  }

  private void forEachStmt(SootMethod method, Consumer<Stmt> consumer) {
    StmtGraph<?> graph = method.getBody().getStmtGraph();
    for (BasicBlock<?> block : graph.getBlocksSorted()) {
      for (Stmt stmt : block.getStmts()) {
        consumer.accept(stmt);
      }
    }
  }

  private String invokeKind(AbstractInvokeExpr expr) {
    if (expr instanceof JVirtualInvokeExpr) return "virtual";
    if (expr instanceof JInterfaceInvokeExpr) return "interface";
    if (expr instanceof JSpecialInvokeExpr) return "special";
    if (expr instanceof JStaticInvokeExpr) return "static";
    if (expr instanceof JDynamicInvokeExpr) return "dynamic";
    throw new IllegalArgumentException(
        "Unknown invoke expression type: " + expr.getClass().getName());
  }
}
