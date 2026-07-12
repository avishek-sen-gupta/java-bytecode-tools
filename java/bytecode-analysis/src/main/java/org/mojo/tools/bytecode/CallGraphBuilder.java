package org.mojo.tools.bytecode;

import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.callgraph.CallGraph;
import sootup.callgraph.ClassHierarchyAnalysisAlgorithm;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Builds a whole-program call graph from compiled .class files using SootUp's Class Hierarchy
 * Analysis algorithm. All non-abstract, body-having project methods are used as entry points,
 * giving whole-program coverage. For every virtual or interface call, all known subtypes are
 * included as targets regardless of instantiation — correct for DI-heavy codebases where objects
 * are rarely created with {@code new}.
 *
 * <p>Step 1 runs CHA to produce the caller→callee graph. Step 2 scans method bodies in parallel to
 * extract callsite line numbers and per-method line ranges. Step 3 collapses compiler-generated
 * bridge methods out of both outputs.
 */
public class CallGraphBuilder {

  private static final Logger log = LoggerFactory.getLogger(CallGraphBuilder.class);
  private static final int PHASE_PARALLELISM = Runtime.getRuntime().availableProcessors() * 2;

  private final BytecodeTracer tracer;
  private final StmtAnalyzer stmtAnalyzer;

  public CallGraphBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.stmtAnalyzer = tracer != null ? tracer.getStmtAnalyzer() : new StmtAnalyzer();
  }

  public record MethodLineRange(int lineStart, int lineEnd) {}

  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, Integer>> callsites,
      Map<String, MethodLineRange> methodLines) {}

  private record BodyExtras(
      Map<String, Map<String, Integer>> callsites,
      Map<String, MethodLineRange> methodLines,
      Set<String> bridgeSigs) {}

  public CallGraphResult buildCallGraph() {
    long totalStart = System.currentTimeMillis();
    log.info("[buildcg] Loading project classes...");
    List<JavaSootClass> projectClasses = tracer.getProjectClasses();
    log.info("[buildcg] Loaded {} classes.", projectClasses.size());

    Map<String, List<String>> rawGraph = buildChaGraph(projectClasses);
    BodyExtras extras = scanBodyExtras(projectClasses);

    log.info("[buildcg] Collapsing {} bridge method(s)...", extras.bridgeSigs().size());
    Map<String, List<String>> graph = collapseBridgeMethods(rawGraph, extras.bridgeSigs());
    Map<String, Map<String, Integer>> callsites =
        collapseCallsiteBridges(extras.callsites(), extras.bridgeSigs(), rawGraph);

    int edges = graph.values().stream().mapToInt(List::size).sum();
    log.info(
        "[buildcg] Complete: {} callers, {} edges. Total: {}",
        graph.size(),
        edges,
        elapsedSecs(totalStart));
    return new CallGraphResult(
        graph,
        Collections.unmodifiableMap(callsites),
        Collections.unmodifiableMap(extras.methodLines()));
  }

  /**
   * Step 1: Run SootUp CHA with all non-abstract project methods as entry points. Translates the
   * resulting CallGraph to a Map<callerSig, List<calleeSig>>, filtering both sides to project
   * methods only.
   */
  private Map<String, List<String>> buildChaGraph(List<JavaSootClass> projectClasses) {
    Set<String> projectSigs =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(SootMethod::hasBody)
            .map(m -> m.getSignature().toString())
            .collect(Collectors.toSet());

    List<MethodSignature> entryPoints =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(m -> m.hasBody() && !m.isAbstract())
            .map(SootMethod::getSignature)
            .collect(Collectors.toList());

    log.info("[buildcg] Running CHA with {} entry points...", entryPoints.size());
    CallGraph cg = new ClassHierarchyAnalysisAlgorithm(tracer.getView()).initialize(entryPoints);
    if (tracer.getView().getTypeHierarchy() instanceof CachingTypeHierarchy caching) {
      caching.logFinalProgress();
    }
    log.info(
        "[buildcg] CHA complete: {} methods, {} edges",
        cg.getMethodSignatures().size(),
        cg.callCount());

    return cg.getMethodSignatures().stream()
        .filter(sig -> projectSigs.contains(sig.toString()))
        .flatMap(
            sig -> {
              List<String> callees =
                  cg.callsFrom(sig).stream()
                      .map(call -> call.getTargetMethodSignature().toString())
                      .filter(projectSigs::contains)
                      .distinct()
                      .collect(Collectors.toList());
              return callees.isEmpty()
                  ? java.util.stream.Stream.empty()
                  : java.util.stream.Stream.of(Map.entry(sig.toString(), callees));
            })
        .collect(
            Collectors.toMap(
                Map.Entry::getKey, Map.Entry::getValue, (a, b) -> a, LinkedHashMap::new));
  }

  /**
   * Step 2: Parallel body scan over all project methods to extract callsite line numbers and
   * per-method source line ranges. Also identifies bridge methods for Step 3.
   */
  private BodyExtras scanBodyExtras(List<JavaSootClass> projectClasses) {
    Map<String, Map<String, Integer>> callsites = new ConcurrentHashMap<>();
    Map<String, MethodLineRange> methodLines = new ConcurrentHashMap<>();
    Set<String> bridgeSigs = ConcurrentHashMap.newKeySet();

    ForkJoinPool pool = new ForkJoinPool(PHASE_PARALLELISM);
    try {
      pool.submit(
              () ->
                  projectClasses.parallelStream()
                      .forEach(
                          cls -> {
                            for (SootMethod method : cls.getMethods()) {
                              if (!method.hasBody()) continue;
                              String mSig = method.getSignature().toString();
                              Body body = method.getBody();
                              List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getNodes());

                              int minL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .filter(l -> l > 0)
                                      .min()
                                      .orElse(-1);
                              int maxL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .filter(l -> l > 0)
                                      .max()
                                      .orElse(-1);
                              boolean isBridge = MethodModifier.isBridge(method.getModifiers());
                              if (isBridge) {
                                bridgeSigs.add(mSig);
                              } else if (minL > 0 && maxL > 0) {
                                methodLines.put(mSig, new MethodLineRange(minL, maxL));
                              }

                              for (Stmt stmt : stmts) {
                                Optional<AbstractInvokeExpr> invokeOpt =
                                    stmtAnalyzer.extractInvoke(stmt);
                                if (invokeOpt.isEmpty()) continue;
                                int line = stmtAnalyzer.stmtLine(stmt);
                                if (line <= 0) continue;
                                String calleeSig = invokeOpt.get().getMethodSignature().toString();
                                callsites
                                    .computeIfAbsent(mSig, k -> new ConcurrentHashMap<>())
                                    .putIfAbsent(calleeSig, line);
                              }
                            }
                          }))
          .join();
    } finally {
      pool.shutdown();
    }
    return new BodyExtras(callsites, methodLines, bridgeSigs);
  }

  private String elapsedSecs(long startMs) {
    return String.format("%.1fs", (System.currentTimeMillis() - startMs) / 1000.0);
  }

  /**
   * Removes compiler-generated bridge methods from the call graph and redirects their callers to
   * the real target methods. Bridge sigs are identified by the caller (via {@code ACC_BRIDGE}).
   */
  Map<String, List<String>> collapseBridgeMethods(
      Map<String, List<String>> graph, Set<String> bridgeSigs) {
    if (bridgeSigs.isEmpty()) return graph;

    Map<String, List<String>> result = new LinkedHashMap<>();
    for (var entry : graph.entrySet()) {
      if (bridgeSigs.contains(entry.getKey())) continue;

      List<String> redirected =
          entry.getValue().stream()
              .flatMap(
                  callee ->
                      bridgeSigs.contains(callee)
                          ? graph.getOrDefault(callee, List.of()).stream()
                              .filter(c -> !c.equals(callee))
                          : java.util.stream.Stream.of(callee))
              .distinct()
              .collect(Collectors.toList());

      result.put(entry.getKey(), redirected);
    }

    log.info("Collapsed {} bridge method(s).", bridgeSigs.size());
    return result;
  }

  /**
   * Redirects callsite entries whose callee is a bridge method to the real target(s), preserving
   * the original callsite line number. Bridge caller entries are removed.
   */
  Map<String, Map<String, Integer>> collapseCallsiteBridges(
      Map<String, Map<String, Integer>> callsites,
      Set<String> bridgeSigs,
      Map<String, List<String>> rawGraph) {
    if (bridgeSigs.isEmpty()) return callsites;
    Map<String, Map<String, Integer>> result = new LinkedHashMap<>();
    for (var outer : callsites.entrySet()) {
      String callerSig = outer.getKey();
      if (bridgeSigs.contains(callerSig)) continue;
      Map<String, Integer> redirected = new LinkedHashMap<>();
      for (var inner : outer.getValue().entrySet()) {
        String calleeSig = inner.getKey();
        int line = inner.getValue();
        if (bridgeSigs.contains(calleeSig)) {
          for (String real : rawGraph.getOrDefault(calleeSig, List.of())) {
            if (!real.equals(calleeSig)) redirected.putIfAbsent(real, line);
          }
        } else {
          redirected.putIfAbsent(calleeSig, line);
        }
      }
      if (!redirected.isEmpty()) result.put(callerSig, redirected);
    }
    return result;
  }
}
