package tools.bytecode;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.jimple.common.stmt.JIfStmt;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.java.core.views.JavaView;

class ReachingConditionsExtractor {

  private final JavaView view;
  private final MethodResolver resolver;
  private final StmtAnalyzer stmtAnalyzer;

  ReachingConditionsExtractor(JavaView view, MethodResolver resolver, StmtAnalyzer stmtAnalyzer) {
    this.view = view;
    this.resolver = resolver;
    this.stmtAnalyzer = stmtAnalyzer;
  }

  /**
   * Forward DFS from method entry to {@code sinkLine}. Returns one result per distinct path, each
   * containing a {@code path_index} and a {@code conditions} list of explicit branch conditions and
   * implicit null conditions accumulated on that path.
   */
  List<Map<String, Object>> extract(String className, String methodName, int sinkLine) {
    SootMethod method = resolver.resolveByName(className, methodName);
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();

    Set<Stmt> sinkStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, sinkLine));
    if (sinkStmts.isEmpty()) {
      throw new RuntimeException(
          "No statement at line " + sinkLine + " in " + className + "." + methodName);
    }

    // Use only terminal sinks: those whose successors are not in the same sink line set.
    // This prevents one path per Jimple stmt when multiple stmts share the same source line.
    Set<Stmt> terminalSinks =
        sinkStmts.stream()
            .filter(s -> graph.successors(s).stream().noneMatch(sinkStmts::contains))
            .collect(Collectors.toCollection(LinkedHashSet::new));

    List<Map<String, Object>> result = new ArrayList<>();
    for (Stmt sink : terminalSinks) {
      List<List<Stmt>> paths = new ArrayList<>();
      dfsForward(
          graph, graph.getStartingStmt(), sink, new ArrayList<>(), new LinkedHashSet<>(), paths);
      for (List<Stmt> path : paths) {
        Map<String, Object> pathResult = new LinkedHashMap<>();
        pathResult.put("path_index", result.size());
        pathResult.put("conditions", conditionsOnPath(graph, path, className));
        result.add(pathResult);
      }
    }
    return result;
  }

  /**
   * DFS forward through the CFG. Tracks visited nodes per path to guard against cycles. Emits the
   * path when it reaches the sink.
   */
  private void dfsForward(
      StmtGraph<?> graph,
      Stmt current,
      Stmt sink,
      List<Stmt> currentPath,
      Set<Stmt> visited,
      List<List<Stmt>> paths) {
    if (visited.contains(current)) return;
    currentPath.add(current);
    visited.add(current);

    if (current == sink) {
      paths.add(new ArrayList<>(currentPath));
    } else {
      for (Stmt succ : graph.successors(current)) {
        dfsForward(graph, succ, sink, currentPath, visited, paths);
      }
    }

    currentPath.remove(currentPath.size() - 1);
    visited.remove(current);
  }

  /** Extracts conditions from a path ordered entry→sink. */
  private List<Map<String, Object>> conditionsOnPath(
      StmtGraph<?> graph, List<Stmt> path, String className) {
    List<Map<String, Object>> conditions = new ArrayList<>();
    for (int i = 0; i < path.size(); i++) {
      Stmt stmt = path.get(i);
      Stmt nextStmt = (i + 1 < path.size()) ? path.get(i + 1) : null;

      if (stmt instanceof JIfStmt && nextStmt != null) {
        conditions.add(explicitCondition((JIfStmt) stmt, nextStmt, graph, className));
      }
      if (stmt instanceof JAssignStmt) {
        JAssignStmt assign = (JAssignStmt) stmt;
        if (assign.getRightOp() instanceof JInstanceFieldRef) {
          conditions.add(
              implicitNullCondition((JInstanceFieldRef) assign.getRightOp(), stmt, className));
        }
      }
    }
    return conditions;
  }

  private Map<String, Object> explicitCondition(
      JIfStmt ifStmt, Stmt nextStmt, StmtGraph<?> graph, String className) {
    List<Stmt> succs = graph.successors(ifStmt);
    // succs.get(0) = fallthrough (false branch), succs.get(1) = jump target (true branch)
    boolean trueBranch = succs.size() > 1 && succs.get(1) == nextStmt;
    String jimple = ifStmt.getCondition().toString();
    Map<String, Object> cond = new LinkedHashMap<>();
    cond.put("type", "explicit");
    cond.put("jimple", jimple);
    cond.put("source", jimple);
    cond.put("polarity", trueBranch ? "true" : "false");
    cond.put("class", className);
    cond.put("line", stmtAnalyzer.stmtLine(ifStmt));
    return cond;
  }

  private Map<String, Object> implicitNullCondition(
      JInstanceFieldRef fieldRef, Stmt stmt, String className) {
    String jimple = fieldRef.toString();
    String source = fieldRef.getBase().toString();
    Map<String, Object> cond = new LinkedHashMap<>();
    cond.put("type", "implicit_null");
    cond.put("jimple", jimple);
    cond.put("source", source);
    cond.put("polarity", "not_null");
    cond.put("class", className);
    cond.put("line", stmtAnalyzer.stmtLine(stmt));
    return cond;
  }
}
