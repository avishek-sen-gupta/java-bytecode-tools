package org.mojo.tools.bytecode;

import java.util.*;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.basic.StmtPositionInfo;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.stmt.*;
import sootup.core.jimple.javabytecode.stmt.JSwitchStmt;
import sootup.core.model.Position;

public final class StmtAnalyzer {

  static final String KEY_LINE = "line";
  static final String KEY_JIMPLE = "jimple";
  static final String KEY_CALL_TARGET = "callTarget";
  static final String KEY_CALL_ARGS = "callArgCount";
  static final String KEY_CALLS = "calls";
  static final String KEY_BRANCH = "branch";

  public int stmtLine(Stmt stmt) {
    StmtPositionInfo posInfo = stmt.getPositionInfo();
    if (posInfo == null) return -1;
    Position pos = posInfo.getStmtPosition();
    if (pos == null) return -1;
    return pos.getFirstLine();
  }

  int minLine(Collection<Stmt> stmts) {
    return stmts.stream().mapToInt(this::stmtLine).filter(l -> l > 0).min().orElse(-1);
  }

  int maxLine(Collection<Stmt> stmts) {
    return stmts.stream().mapToInt(this::stmtLine).max().orElse(-1);
  }

  public Optional<AbstractInvokeExpr> extractInvoke(Stmt stmt) {
    if (stmt instanceof JInvokeStmt) {
      return ((JInvokeStmt) stmt).getInvokeExpr();
    } else if (stmt instanceof JAssignStmt) {
      return ((JAssignStmt) stmt).getInvokeExpr();
    }
    return Optional.empty();
  }

  List<Stmt> stmtsAtLine(StmtGraph<?> graph, int line) {
    return graph.getNodes().stream()
        .filter(stmt -> stmtLine(stmt) == line)
        .collect(Collectors.toList());
  }

  List<StmtDetail> buildStmtDetails(List<Stmt> stmts) {
    return stmts.stream().map(this::toStmtDetail).collect(Collectors.toList());
  }

  private StmtDetail toStmtDetail(Stmt stmt) {
    Optional<AbstractInvokeExpr> invoke = extractInvoke(stmt);
    String callTarget =
        invoke
            .map(
                inv -> {
                  var sig = inv.getMethodSignature();
                  return sig.getDeclClassType().getFullyQualifiedName() + "." + sig.getName();
                })
            .orElse(null);
    int callArgCount = invoke.map(AbstractInvokeExpr::getArgCount).orElse(0);
    String branch =
        stmt instanceof JIfStmt
            ? ((JIfStmt) stmt).getCondition().toString()
            : stmt instanceof JSwitchStmt ? "switch" : null;
    return new StmtDetail(stmtLine(stmt), stmt.toString(), callTarget, callArgCount, branch);
  }

  /**
   * Merges consecutive statements at the same source line into one entry. Uses a fold via
   * Stream.collect — accumulates into a growing list, merging into the last element when lines are
   * consecutive.
   */
  List<SourceLine> deduplicateToSourceLines(List<StmtDetail> stmtDetails) {
    return stmtDetails.stream().collect(ArrayList::new, this::foldDetail, List::addAll);
  }

  private void foldDetail(List<SourceLine> acc, StmtDetail detail) {
    if (!acc.isEmpty() && acc.get(acc.size() - 1).line() == detail.line()) {
      SourceLine last = acc.remove(acc.size() - 1);
      acc.add(mergeDetail(last, detail));
    } else {
      acc.add(toSourceLine(detail));
    }
  }

  private SourceLine toSourceLine(StmtDetail detail) {
    List<String> calls =
        detail.callTarget() != null ? new ArrayList<>(List.of(detail.callTarget())) : null;
    return new SourceLine(detail.line(), calls, detail.branch());
  }

  private SourceLine mergeDetail(SourceLine existing, StmtDetail detail) {
    List<String> calls = existing.calls() != null ? new ArrayList<>(existing.calls()) : null;
    if (detail.callTarget() != null) {
      if (calls == null) calls = new ArrayList<>();
      calls.add(detail.callTarget());
    }
    String branch = detail.branch() != null ? detail.branch() : existing.branch();
    return new SourceLine(existing.line(), calls, branch);
  }

  int findCallSiteLine(CallFrame caller, CallFrame callee) {
    String calleeTarget = callee.className() + "." + callee.methodName();

    // Exact match attempt
    int line =
        caller.sourceTrace().stream()
            .filter(entry -> entry.calls() != null)
            .flatMapToInt(
                entry -> {
                  if (entry.calls().stream().anyMatch(call -> call.equals(calleeTarget))) {
                    return java.util.stream.IntStream.of(entry.line());
                  }
                  return java.util.stream.IntStream.empty();
                })
            .findFirst()
            .orElse(-1);

    if (line != -1) return line;

    // Fallback: match by method name only (interface→impl dispatch)
    return caller.sourceTrace().stream()
        .filter(entry -> entry.calls() != null)
        .flatMapToInt(
            entry -> {
              if (entry.calls().stream()
                  .anyMatch(call -> call.endsWith("." + callee.methodName()))) {
                return java.util.stream.IntStream.of(entry.line());
              }
              return java.util.stream.IntStream.empty();
            })
        .findFirst()
        .orElse(-1);
  }
}
