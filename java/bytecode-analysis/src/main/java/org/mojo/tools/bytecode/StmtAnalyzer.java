package org.mojo.tools.bytecode;

import java.util.*;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.basic.StmtPositionInfo;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.stmt.*;
import sootup.core.jimple.javabytecode.stmt.JSwitchStmt;
import sootup.core.model.Position;

public final class StmtAnalyzer {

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
   * Build merged {@link SourceLine}s straight from statements, without materialising {@code
   * Stmt.toString()} for each one. Equivalent to {@code
   * deduplicateToSourceLines(buildStmtDetails(stmts))} but skips the intermediate {@link
   * StmtDetail} (whose {@code jimple} text cfg-root's frame output never emits). Used by the
   * cfg-root frame path; the {@code trace} command still uses the StmtDetail path, which keeps the
   * text.
   */
  List<SourceLine> toSourceLines(List<Stmt> stmts) {
    if (stmts.isEmpty()) return List.of();
    List<SourceLine> result = new ArrayList<>();
    for (Stmt stmt : stmts) {
      SourceLine current = toSourceLine(stmt);
      if (!result.isEmpty() && result.get(result.size() - 1).line() == current.line()) {
        result.add(mergeSourceLine(result.remove(result.size() - 1), current));
      } else {
        result.add(current);
      }
    }
    return Collections.unmodifiableList(result);
  }

  private SourceLine toSourceLine(Stmt stmt) {
    Optional<AbstractInvokeExpr> invoke = extractInvoke(stmt);
    List<String> calls =
        invoke
            .map(
                inv -> {
                  var sig = inv.getMethodSignature();
                  return List.of(
                      sig.getDeclClassType().getFullyQualifiedName() + "." + sig.getName());
                })
            .orElse(List.of());
    String branch =
        stmt instanceof JIfStmt
            ? ((JIfStmt) stmt).getCondition().toString()
            : stmt instanceof JSwitchStmt ? "switch" : null;
    return new SourceLine(stmtLine(stmt), calls, branch);
  }

  private SourceLine mergeSourceLine(SourceLine existing, SourceLine next) {
    List<String> newCalls =
        next.calls().isEmpty()
            ? existing.calls()
            : Stream.concat(existing.calls().stream(), next.calls().stream()).toList();
    String branch = next.branch() != null ? next.branch() : existing.branch();
    return new SourceLine(existing.line(), newCalls, branch);
  }

  /**
   * Merges consecutive statements at the same source line into one entry. Uses a sequential fold
   * that groups adjacent same-line entries — the calls list for each line accumulates all call
   * targets found across statements on that line.
   */
  List<SourceLine> deduplicateToSourceLines(List<StmtDetail> stmtDetails) {
    if (stmtDetails.isEmpty()) return List.of();
    List<SourceLine> result = new ArrayList<>();
    for (StmtDetail detail : stmtDetails) {
      if (!result.isEmpty() && result.get(result.size() - 1).line() == detail.line()) {
        SourceLine merged = mergeDetail(result.remove(result.size() - 1), detail);
        result.add(merged);
      } else {
        result.add(toSourceLine(detail));
      }
    }
    return Collections.unmodifiableList(result);
  }

  private SourceLine toSourceLine(StmtDetail detail) {
    List<String> calls = detail.callTarget() != null ? List.of(detail.callTarget()) : List.of();
    return new SourceLine(detail.line(), calls, detail.branch());
  }

  private SourceLine mergeDetail(SourceLine existing, StmtDetail detail) {
    List<String> newCalls =
        detail.callTarget() != null
            ? Stream.concat(existing.calls().stream(), Stream.of(detail.callTarget())).toList()
            : existing.calls();
    String branch = detail.branch() != null ? detail.branch() : existing.branch();
    return new SourceLine(existing.line(), newCalls, branch);
  }
}
