package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;

class FrameBuilder {

  private final StmtAnalyzer stmtAnalyzer;

  FrameBuilder(StmtAnalyzer stmtAnalyzer) {
    this.stmtAnalyzer = stmtAnalyzer;
  }

  CallFrame buildFrame(SootMethod method, String sig) {
    String methodClass = method.getDeclaringClassType().getFullyQualifiedName();
    Body body = method.getBody();
    List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getStmts());
    List<StmtDetail> details = stmtAnalyzer.buildStmtDetails(stmts);
    List<SourceLine> srcTrace = stmtAnalyzer.deduplicateToSourceLines(details);
    int minL = stmtAnalyzer.minLine(stmts);
    int maxL = stmtAnalyzer.maxLine(stmts);
    return new CallFrame(methodClass, method.getName(), sig, minL, maxL, srcTrace, details);
  }

  /** Lightweight frame — only line ranges and a minimal sourceTrace for callSiteLine resolution. */
  CallFrame buildFlatFrame(SootMethod method, String sig) {
    String methodClass = method.getDeclaringClassType().getFullyQualifiedName();
    Body body = method.getBody();
    List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getStmts());
    int minL = stmtAnalyzer.minLine(stmts);
    int maxL = stmtAnalyzer.maxLine(stmts);
    List<SourceLine> callTrace =
        stmts.stream()
            .flatMap(
                stmt -> {
                  int line = stmtAnalyzer.stmtLine(stmt);
                  if (line <= 0) return Stream.empty();
                  return stmtAnalyzer.extractInvoke(stmt).stream()
                      .map(
                          invoke -> {
                            MethodSignature callSig = invoke.getMethodSignature();
                            String callTarget =
                                callSig.getDeclClassType().getFullyQualifiedName()
                                    + "."
                                    + callSig.getName();
                            return new SourceLine(line, List.of(callTarget), null);
                          });
                })
            .collect(Collectors.toList());
    return new CallFrame(methodClass, method.getName(), sig, minL, maxL, callTrace, List.of());
  }
}
