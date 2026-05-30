package org.mojo.tools.bytecode;

import java.util.*;
import org.mojo.tools.bytecode.output.CallTree;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;
import sootup.core.model.SootMethod;

public class ReverseCallTreeBuilder {

  private final BytecodeTracer tracer;

  public ReverseCallTreeBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
  }

  public CallTree build(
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

    Map<String, CallTreeNode> nodes = new LinkedHashMap<>();
    List<CallTreeEdge> calls = new ArrayList<>();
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

    return new CallTree(nodes, calls, metadata);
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

  private CallTreeNode buildNode(String sig) {
    String className = extractClassName(sig);
    String methodName = extractMethodName(sig);
    int lineStart = -1, lineEnd = -1, sourceLineCount = 0;
    try {
      var method = tracer.resolveMethod(sig);
      if (method.hasBody()) {
        var analyzer = new StmtAnalyzer();
        var stmts = method.getBody().getStmtGraph().getNodes();
        lineStart = analyzer.minLine(stmts);
        lineEnd = analyzer.maxLine(stmts);
        sourceLineCount = lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0;
      }
    } catch (Exception e) {
      /* best-effort */
    }
    return new CallTreeNode(
        "java_method", className, methodName, sig, lineStart, lineEnd, sourceLineCount);
  }

  private CallTreeEdge buildCall(String from, String to) {
    return new CallTreeEdge(from, to, 0, Map.of(), null);
  }

  private static String extractClassName(String sig) {
    return sig.substring(1, sig.indexOf(':'));
  }

  private static String extractMethodName(String sig) {
    return sig.substring(sig.lastIndexOf(' ') + 1, sig.indexOf('('));
  }
}
