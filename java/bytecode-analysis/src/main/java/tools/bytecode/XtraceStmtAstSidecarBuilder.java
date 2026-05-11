package tools.bytecode;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import sootup.core.graph.BasicBlock;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;

/** Builds the stmt-AST sidecar keyed by deterministic global stmt IDs. */
final class XtraceStmtAstSidecarBuilder {

  private final StmtAnalyzer stmtAnalyzer;
  private final JimpleStmtJsonSerializer stmtSerializer;

  XtraceStmtAstSidecarBuilder(StmtAnalyzer stmtAnalyzer) {
    this.stmtAnalyzer = stmtAnalyzer;
    this.stmtSerializer = new JimpleStmtJsonSerializer();
  }

  Map<String, Object> build(List<SootMethod> methods) {
    Map<String, Object> sidecar = new LinkedHashMap<>();
    for (SootMethod method : methods) {
      StatementIdIndex ids = StatementIdIndex.create(method);
      for (BasicBlock<?> block : method.getBody().getStmtGraph().getBlocksSorted()) {
        for (Stmt stmt : block.getStmts()) {
          Map<String, Object> ast = stmtSerializer.serialize(stmt);
          Map<String, Object> entry = new LinkedHashMap<>();
          entry.put("methodSignature", method.getSignature().toString());
          entry.put("line", stmtAnalyzer.stmtLine(stmt));
          entry.put("stmtKind", stmt.getClass().getSimpleName());
          entry.put("jimple", stmt.toString());
          entry.put("ast", ast);
          entry.put("sourceNames", stmtSerializer.collectSourceNames(ast));
          sidecar.put(ids.globalId(stmt), entry);
        }
      }
    }
    return sidecar;
  }
}
