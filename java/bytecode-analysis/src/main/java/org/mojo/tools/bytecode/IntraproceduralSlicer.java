package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class IntraproceduralSlicer {

  private final JavaView view;
  private final MethodResolver resolver;
  private final StmtAnalyzer stmtAnalyzer;

  IntraproceduralSlicer(JavaView view, MethodResolver resolver, StmtAnalyzer stmtAnalyzer) {
    this.view = view;
    this.resolver = resolver;
    this.stmtAnalyzer = stmtAnalyzer;
  }

  Map<String, Object> trace(String className, int fromLine, int toLine) {
    ClassType classType = view.getIdentifierFactory().getClassType(className);
    JavaSootClass clazz =
        view.getClass(classType)
            .orElseThrow(() -> new RuntimeException("Class not found: " + className));

    List<SootMethod> candidateMethods = resolver.findMethodsContainingLine(clazz, toLine);
    if (candidateMethods.isEmpty()) {
      candidateMethods = resolver.findMethodsContainingLine(clazz, fromLine);
    }
    if (candidateMethods.isEmpty()) {
      throw new RuntimeException(
          "No method found containing line " + toLine + " or " + fromLine + " in " + className);
    }

    List<Map<String, Object>> allTraces =
        candidateMethods.stream()
            .flatMap(method -> buildMethodTrace(method, fromLine, toLine).stream())
            .collect(Collectors.toList());

    Map<String, Object> result = new LinkedHashMap<>();
    result.put("class", className);
    result.put("fromLine", fromLine);
    result.put("toLine", toLine);
    result.put("traces", allTraces);
    return result;
  }

  private Optional<Map<String, Object>> buildMethodTrace(
      SootMethod method, int fromLine, int toLine) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    Set<Stmt> fromStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, fromLine));
    Set<Stmt> toStmts = new LinkedHashSet<>(stmtAnalyzer.stmtsAtLine(graph, toLine));
    if (toStmts.isEmpty()) return Optional.empty();

    List<List<Stmt>> paths = backtrack(graph, fromStmts, toStmts);
    if (paths.isEmpty() && !fromStmts.isEmpty()) return Optional.empty();

    List<Map<String, Object>> pathMaps =
        paths.stream().map(this::buildPathMap).collect(Collectors.toList());

    Map<String, Object> methodTrace = new LinkedHashMap<>();
    methodTrace.put("method", method.getName());
    methodTrace.put("methodSignature", method.getSignature().toString());
    methodTrace.put("paths", pathMaps);
    return Optional.of(methodTrace);
  }

  private Map<String, Object> buildPathMap(List<Stmt> pathStmts) {
    List<StmtDetail> stmtDetails = stmtAnalyzer.buildStmtDetails(pathStmts);
    List<SourceLine> sourceTrace = stmtAnalyzer.deduplicateToSourceLines(stmtDetails);
    Map<String, Object> pathMap = new LinkedHashMap<>();
    pathMap.put("stmtCount", pathStmts.size());
    pathMap.put("sourceLineCount", sourceTrace.size());
    pathMap.put("sourceTrace", sourceTrace);
    pathMap.put("stmtDetails", stmtDetails);
    return pathMap;
  }

  /**
   * DFS backward from each sink in {@code toStmts}; returns one {@code List<Stmt>} per distinct
   * path (each path ordered entry→sink). Stops at {@code fromStmts} when non-empty, otherwise
   * backtracks to method entry. Uses an imperative stack-based DFS — path-tracking is inherently
   * stateful and has no idiomatic functional equivalent in Java.
   *
   * <p>Multiple Jimple statements may map to the same source line. DFS starts only from the
   * terminal sink(s) — those whose successors are not in {@code toStmts} — to avoid producing
   * duplicate paths for each Jimple stmt at the sink line.
   */
  private List<List<Stmt>> backtrack(StmtGraph<?> graph, Set<Stmt> fromStmts, Set<Stmt> toStmts) {
    Set<Stmt> terminalSinks =
        toStmts.stream()
            .filter(s -> graph.successors(s).stream().noneMatch(toStmts::contains))
            .collect(Collectors.toCollection(LinkedHashSet::new));
    List<List<Stmt>> paths = new ArrayList<>();
    for (Stmt sink : terminalSinks) {
      List<Stmt> currentPath = new ArrayList<>();
      currentPath.add(sink);
      Set<Stmt> visited = new LinkedHashSet<>();
      visited.add(sink);
      dfsPaths(graph, fromStmts, sink, currentPath, visited, paths);
    }
    return paths;
  }

  private void dfsPaths(
      StmtGraph<?> graph,
      Set<Stmt> fromStmts,
      Stmt current,
      List<Stmt> currentPath,
      Set<Stmt> visited,
      List<List<Stmt>> paths) {
    if (!fromStmts.isEmpty() && fromStmts.contains(current)) {
      paths.add(reversed(currentPath));
      return;
    }

    List<Stmt> preds =
        graph.predecessors(current).stream()
            .filter(p -> !visited.contains(p))
            .collect(Collectors.toList());

    if (preds.isEmpty()) {
      if (fromStmts.isEmpty()) {
        paths.add(reversed(currentPath));
      }
      return;
    }

    for (Stmt pred : preds) {
      currentPath.add(pred);
      visited.add(pred);
      dfsPaths(graph, fromStmts, pred, currentPath, visited, paths);
      currentPath.remove(currentPath.size() - 1);
      visited.remove(pred);
    }
  }

  private static List<Stmt> reversed(List<Stmt> path) {
    List<Stmt> copy = new ArrayList<>(path);
    Collections.reverse(copy);
    return copy;
  }
}
