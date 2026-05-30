package org.mojo.tools.bytecode;

import java.util.*;
import sootup.core.model.SootMethod;

public class ReverseCallTreeBuilder {

  private final BytecodeTracer tracer;

  public ReverseCallTreeBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
  }

  public Map<String, Object> build(
      String toClass,
      String toMethod,
      String fromClass,
      int fromLine,
      int maxDepth,
      int maxChains) {
    var targetMethod = tracer.resolveMethodByName(toClass, toMethod);
    String targetSig = targetMethod.getSignature().toString();

    Map<String, List<String>> reverseMap = buildReverseMap();
    Set<String> reachable = bfsBackward(targetSig, reverseMap, maxDepth);
    List<List<String>> chains = enumerateChains(targetSig, reachable, reverseMap, maxChains);

    Map<String, Object> nodes = new LinkedHashMap<>();
    List<Map<String, Object>> calls = new ArrayList<>();
    for (List<String> chain : chains) {
      for (int i = 0; i < chain.size(); i++) {
        String sig = chain.get(i);
        if (!nodes.containsKey(sig)) nodes.put(sig, buildNode(sig));
        if (i + 1 < chain.size()) {
          String caller = chain.get(i + 1);
          if (!nodes.containsKey(caller)) nodes.put(caller, buildNode(caller));
          calls.add(buildCall(caller, sig));
        }
      }
    }
    if (nodes.isEmpty()) nodes.put(targetSig, buildNode(targetSig));

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "rev-calltree");
    metadata.put("toClass", toClass);
    metadata.put("toMethod", toMethod);
    if (fromClass != null) metadata.put("fromClass", fromClass);
    if (fromLine > 0) metadata.put("fromLine", fromLine);

    return Map.of("nodes", nodes, "calls", calls, "metadata", metadata);
  }

  private Map<String, List<String>> buildReverseMap() {
    Map<String, List<String>> reverseMap = new HashMap<>();
    var analyzer = new StmtAnalyzer();
    tracer
        .getProjectClasses()
        .forEach(
            cls ->
                cls.getMethods().stream()
                    .filter(SootMethod::hasBody)
                    .forEach(
                        method -> {
                          String callerSig = method.getSignature().toString();
                          method
                              .getBody()
                              .getStmtGraph()
                              .getNodes()
                              .forEach(
                                  stmt ->
                                      analyzer
                                          .extractInvoke(stmt)
                                          .ifPresent(
                                              invoke -> {
                                                String calleeSig =
                                                    invoke.getMethodSignature().toString();
                                                reverseMap
                                                    .computeIfAbsent(
                                                        calleeSig, k -> new ArrayList<>())
                                                    .add(callerSig);
                                              }));
                        }));
    return reverseMap;
  }

  private Set<String> bfsBackward(
      String target, Map<String, List<String>> reverseMap, int maxDepth) {
    Set<String> visited = new LinkedHashSet<>();
    Deque<String> queue = new ArrayDeque<>();
    Map<String, Integer> depths = new HashMap<>();
    queue.add(target);
    depths.put(target, 0);
    while (!queue.isEmpty()) {
      String sig = queue.poll();
      if (visited.contains(sig)) continue;
      visited.add(sig);
      int d = depths.getOrDefault(sig, 0);
      if (maxDepth > 0 && d >= maxDepth) continue;
      for (String caller : reverseMap.getOrDefault(sig, List.of())) {
        if (!visited.contains(caller)) {
          queue.add(caller);
          depths.put(caller, d + 1);
        }
      }
    }
    return visited;
  }

  private List<List<String>> enumerateChains(
      String target, Set<String> reachable, Map<String, List<String>> reverseMap, int maxChains) {
    List<List<String>> chains = new ArrayList<>();
    enumerateDfs(
        target, reachable, reverseMap, new ArrayList<>(List.of(target)), chains, maxChains);
    if (chains.isEmpty()) chains.add(List.of(target));
    return chains;
  }

  private void enumerateDfs(
      String sig,
      Set<String> reachable,
      Map<String, List<String>> reverseMap,
      List<String> path,
      List<List<String>> chains,
      int maxChains) {
    List<String> callers =
        reverseMap.getOrDefault(sig, List.of()).stream()
            .filter(reachable::contains)
            .filter(c -> !path.contains(c))
            .toList();
    if (callers.isEmpty()) {
      chains.add(new ArrayList<>(path));
      return;
    }
    for (String caller : callers) {
      if (maxChains > 0 && chains.size() >= maxChains) return;
      path.add(caller);
      enumerateDfs(caller, reachable, reverseMap, path, chains, maxChains);
      path.removeLast();
    }
  }

  private Map<String, Object> buildNode(String sig) {
    Map<String, Object> node = new LinkedHashMap<>();
    node.put("node_type", "java_method");
    node.put("class", extractClassName(sig));
    node.put("method", extractMethodName(sig));
    node.put("methodSignature", sig);
    try {
      var method = tracer.resolveMethod(sig);
      if (method.hasBody()) {
        var analyzer = new StmtAnalyzer();
        var stmts = method.getBody().getStmtGraph().getNodes();
        int lineStart = analyzer.minLine(stmts);
        int lineEnd = analyzer.maxLine(stmts);
        node.put("lineStart", lineStart);
        node.put("lineEnd", lineEnd);
        node.put(
            "sourceLineCount", lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0);
      }
    } catch (Exception e) {
      /* best-effort */
    }
    return node;
  }

  private Map<String, Object> buildCall(String from, String to) {
    return Map.of("from", from, "to", to, "edge_info", Map.of());
  }

  private static String extractClassName(String sig) {
    return sig.substring(1, sig.indexOf(':'));
  }

  private static String extractMethodName(String sig) {
    return sig.substring(sig.lastIndexOf(' ') + 1, sig.indexOf('('));
  }
}
