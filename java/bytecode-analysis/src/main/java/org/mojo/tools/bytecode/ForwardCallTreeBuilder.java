package org.mojo.tools.bytecode;

import java.util.*;
import java.util.regex.Pattern;
import org.mojo.tools.bytecode.output.CallTree;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;

public class ForwardCallTreeBuilder {

  private final BytecodeTracer tracer;

  public ForwardCallTreeBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
  }

  public CallTree build(String fromClass, String fromMethod, List<String> patterns, int maxDepth) {
    var method = tracer.resolveMethodByName(fromClass, fromMethod);
    String rootSig = method.getSignature().toString();
    List<Pattern> compiled = patterns.stream().map(Pattern::compile).toList();

    Map<String, CallTreeNode> nodes = new LinkedHashMap<>();
    List<CallTreeEdge> calls = new ArrayList<>();
    traverse(rootSig, compiled, new HashSet<>(), new LinkedHashSet<>(), nodes, calls, 0, maxDepth);

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "calltree");
    metadata.put("entryClass", fromClass);
    metadata.put("entryMethod", fromMethod);
    metadata.put("root", rootSig);

    return new CallTree(nodes, calls, metadata);
  }

  private void traverse(
      String sig,
      List<Pattern> patterns,
      Set<String> visited,
      Set<String> onPath,
      Map<String, CallTreeNode> nodes,
      List<CallTreeEdge> calls,
      int depth,
      int maxDepth) {
    if (visited.contains(sig)) return;
    visited.add(sig);

    try {
      var method = tracer.resolveMethod(sig);
      nodes.put(sig, buildNode(sig, method));

      if (maxDepth > 0 && depth >= maxDepth) return;

      onPath.add(sig);
      for (var site : getCalleeSites(method)) {
        if (!matchesAny(site.sig(), patterns)) continue;
        boolean cycle = onPath.contains(site.sig());
        calls.add(buildCall(sig, site.sig(), site.callSiteLine(), cycle));
        if (!cycle) {
          traverse(site.sig(), patterns, visited, onPath, nodes, calls, depth + 1, maxDepth);
        }
      }
      onPath.remove(sig);
    } catch (Exception e) {
      // callee not resolvable — skip
    }
  }

  private CallTreeNode buildNode(String sig, SootMethod method) {
    String className = extractClassName(sig);
    String methodName = extractMethodName(sig);
    int lineStart = -1;
    int lineEnd = -1;
    if (method.hasBody()) {
      var analyzer = new StmtAnalyzer();
      var stmts = method.getBody().getStmtGraph().getNodes();
      lineStart = analyzer.minLine(stmts);
      lineEnd = analyzer.maxLine(stmts);
    }
    int sourceLineCount = lineEnd >= lineStart && lineStart > 0 ? lineEnd - lineStart + 1 : 0;
    return new CallTreeNode(
        "java_method", className, methodName, sig, lineStart, lineEnd, sourceLineCount);
  }

  private CallTreeEdge buildCall(String from, String to, int callSiteLine, boolean cycle) {
    return new CallTreeEdge(from, to, callSiteLine, Map.of(), cycle ? Boolean.TRUE : null);
  }

  private record CalleeSite(String sig, int callSiteLine) {}

  private List<CalleeSite> getCalleeSites(SootMethod method) {
    if (!method.hasBody()) return List.of();
    var analyzer = new StmtAnalyzer();
    List<CalleeSite> sites = new ArrayList<>();
    for (Stmt stmt : method.getBody().getStmtGraph().getNodes()) {
      analyzer
          .extractInvoke(stmt)
          .ifPresent(
              invoke -> {
                int line = analyzer.stmtLine(stmt);
                sites.add(new CalleeSite(invoke.getMethodSignature().toString(), line));
              });
    }
    return sites;
  }

  private boolean matchesAny(String sig, List<Pattern> patterns) {
    if (patterns.isEmpty()) return true;
    return patterns.stream().anyMatch(p -> p.matcher(sig).find());
  }

  private static String extractClassName(String sig) {
    return sig.substring(1, sig.indexOf(':'));
  }

  private static String extractMethodName(String sig) {
    return sig.substring(sig.lastIndexOf(' ') + 1, sig.indexOf('('));
  }
}
