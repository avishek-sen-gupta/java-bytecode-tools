package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.artifact.ConstParamEdge;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.LocalEdge;
import org.mojo.tools.bytecode.artifact.ParamEdge;
import org.mojo.tools.bytecode.artifact.ReturnEdge;
import org.mojo.tools.bytecode.artifact.StmtKind;
import org.mojo.tools.bytecode.output.CallTreeEdge;

public class InterProcEdgeBuilder {

  private static final String TARGET_METHOD_SIGNATURE = "targetMethodSignature";
  private static final Pattern NUMERIC_LITERAL = Pattern.compile("^-?\\d+(\\.\\d+)?[LlFfDd]?$");
  private static final Pattern PARAM_IDENTITY =
      Pattern.compile("^\\w[\\w$#]* := @parameter(\\d+):");

  private record ParamTarget(DdgNode node, int index) {}

  /**
   * The identity of an inter-procedural edge. calltree emits one call edge per invoke statement,
   * but these passes resolve a call site from the caller's own nodes, so k statements of one pair
   * would otherwise do k-squared work and state every edge k times.
   */
  private record CallPair(String caller, String callee) {}

  private static Collection<CallPair> pairs(List<CallTreeEdge> calls) {
    return calls.stream()
        .map(call -> new CallPair(call.fromSig(), call.to()))
        .collect(Collectors.toCollection(LinkedHashSet::new));
  }

  /**
   * What both passes look up. Built once per build(): each map replaces work that used to be redone
   * for every call edge, and again for every repeat of the same pair.
   */
  private record Index(
      Map<String, Map<String, List<DdgNode>>> callSitesByCaller,
      Map<String, List<ParamTarget>> paramTargetsByMethod,
      Map<String, List<DdgNode>> returnNodesByMethod) {

    List<DdgNode> callSites(String caller, String calleeSubSignature) {
      return callSitesByCaller
          .getOrDefault(caller, Map.of())
          .getOrDefault(calleeSubSignature, List.of());
    }

    List<ParamTarget> paramTargets(String callee) {
      return paramTargetsByMethod.getOrDefault(callee, List.of());
    }

    List<DdgNode> returnNodes(String callee) {
      return returnNodesByMethod.getOrDefault(callee, List.of());
    }
  }

  private Index index(List<DdgNode> nodes) {
    Map<String, Map<String, List<DdgNode>>> callSitesByCaller = new HashMap<>();
    Map<String, List<ParamTarget>> paramTargetsByMethod = new HashMap<>();
    Map<String, List<DdgNode>> returnNodesByMethod = new HashMap<>();
    for (DdgNode node : nodes) {
      switch (node.kind()) {
        case ASSIGN_INVOKE, INVOKE -> {
          // A call site with no recorded target could never match a callee, so it is not indexed.
          String target = node.call().getOrDefault(TARGET_METHOD_SIGNATURE, "");
          if (!target.isEmpty()) {
            callSitesByCaller
                .computeIfAbsent(node.method(), method -> new HashMap<>())
                .computeIfAbsent(extractSubSignature(target), sub -> new ArrayList<>())
                .add(node);
          }
        }
        case IDENTITY -> {
          Matcher parameter = PARAM_IDENTITY.matcher(node.stmt());
          if (parameter.find()) {
            paramTargetsByMethod
                .computeIfAbsent(node.method(), method -> new ArrayList<>())
                .add(new ParamTarget(node, Integer.parseInt(parameter.group(1))));
          }
        }
        case RETURN ->
            returnNodesByMethod
                .computeIfAbsent(node.method(), method -> new ArrayList<>())
                .add(node);
        default -> {}
      }
    }
    return new Index(callSitesByCaller, paramTargetsByMethod, returnNodesByMethod);
  }

  /**
   * Only the PARAM pass resolves a node by id, so only it builds this. Duplicate ids are corrupt
   * input and still throw, but the RETURN pass no longer inherits that from a map it never reads.
   */
  private static Map<String, DdgNode> byId(List<DdgNode> nodes) {
    return nodes.stream().collect(Collectors.toMap(DdgNode::id, node -> node));
  }

  /**
   * Build all inter-procedural edges (PARAM + RETURN) from DDG nodes, LOCAL edges, and call list.
   */
  public List<DdgEdge> build(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    Index index = index(nodes);
    Collection<CallPair> pairs = pairs(calls);
    Set<DdgEdge> distinct =
        new LinkedHashSet<>(paramEdges(index, byId(nodes), byTarget(localEdges), pairs));
    distinct.addAll(returnEdges(index, pairs));
    return List.copyOf(distinct);
  }

  /**
   * Builds RETURN edges from callee RETURN nodes to caller ASSIGN_INVOKE call sites.
   *
   * <p>An INVOKE call site discards the result, so it is not a destination for a RETURN edge.
   *
   * @param nodes List of DdgNode objects across all methods
   * @param calls List of CallTreeEdge objects with caller (fromSig) and callee (to) signatures
   * @return List of DdgEdge objects representing RETURN edges
   */
  public List<DdgEdge> buildReturnEdges(List<DdgNode> nodes, List<CallTreeEdge> calls) {
    return List.copyOf(new LinkedHashSet<>(returnEdges(index(nodes), pairs(calls))));
  }

  private List<DdgEdge> returnEdges(Index index, Collection<CallPair> pairs) {
    List<DdgEdge> edges = new ArrayList<>();
    for (CallPair pair : pairs) {
      List<DdgNode> assignInvokeNodes =
          index.callSites(pair.caller(), extractSubSignature(pair.callee())).stream()
              .filter(node -> node.kind() == StmtKind.ASSIGN_INVOKE)
              .toList();
      for (DdgNode returnNode : index.returnNodes(pair.callee())) {
        for (DdgNode assignInvokeNode : assignInvokeNodes) {
          edges.add(new DdgEdge(returnNode.id(), assignInvokeNode.id(), new ReturnEdge()));
        }
      }
    }
    return edges;
  }

  /**
   * Extract the sub-signature (method name + parameter types) from a full Soot method signature.
   * E.g., from {@code <com.example.Foo: int bar(String,int)>} returns {@code bar(String,int)}.
   */
  public String extractSubSignature(String methodSignature) {
    int parenOpen = methodSignature.indexOf('(');
    if (parenOpen < 0) return methodSignature;
    int nameStart = methodSignature.lastIndexOf(' ', parenOpen) + 1;
    int parenClose = methodSignature.lastIndexOf(')');
    if (parenClose < 0) return methodSignature;
    return methodSignature.substring(nameStart, parenClose + 1);
  }

  /**
   * Extract the argument name at position {@code paramIndex} from a Jimple call-site statement.
   * Returns empty string if index is out of bounds or the arg list is empty.
   */
  public String extractArgLocal(String stmt, int paramIndex) {
    int open = stmt.lastIndexOf('(');
    int close = stmt.lastIndexOf(')');
    if (open < 0 || close < 0 || close <= open) return "";
    String args = stmt.substring(open + 1, close).trim();
    if (args.isEmpty()) return "";
    String[] parts = args.split(",");
    if (paramIndex >= parts.length) return "";
    return parts[paramIndex].trim();
  }

  /**
   * Find the reaching-def node ID for a given local at a call site, among the LOCAL edges pointing
   * at it. Returns empty string if there is none.
   *
   * <p>The edges arrive grouped by target, but the LocalEdge test stays here: grouping is a lookup,
   * not a semantic filter, and a caller handing this a heap edge must still get nothing back.
   */
  public String findReachingDefId(
      String callSiteNodeId,
      String argLocal,
      Map<String, List<DdgEdge>> edgesByTarget,
      Map<String, DdgNode> nodeIndex) {
    for (DdgEdge edge : edgesByTarget.getOrDefault(callSiteNodeId, List.of())) {
      if (!(edge.edgeInfo() instanceof LocalEdge)) continue;
      DdgNode fromNode = nodeIndex.get(edge.from());
      if (fromNode == null) continue;
      String stmt = fromNode.stmt();
      if (stmt.startsWith(argLocal + " = ") || stmt.startsWith(argLocal + " := ")) {
        return edge.from();
      }
    }
    return "";
  }

  private static Map<String, List<DdgEdge>> byTarget(List<DdgEdge> edges) {
    return edges.stream()
        .filter(edge -> edge.edgeInfo() instanceof LocalEdge)
        .collect(Collectors.groupingBy(DdgEdge::to));
  }

  /**
   * Returns true if the argument string is a Jimple constant (no reaching-def to track). Constants:
   * null, true, false, numeric literals, string literals, empty string.
   */
  public boolean isConstantArg(String arg) {
    if (arg.isEmpty()) return true;
    if ("null".equals(arg) || "true".equals(arg) || "false".equals(arg)) return true;
    if (arg.startsWith("\"")) return true;
    return NUMERIC_LITERAL.matcher(arg).matches();
  }

  /**
   * PARAM edges: connect the reaching definition of each argument at the call site to the
   * corresponding {@code @parameterN} IDENTITY node in the callee. A constant argument has no
   * reaching definition, so it gets a CONST_PARAM edge from the call site instead, carrying the
   * literal.
   *
   * <p>Skips: {@code @this} identity, parameters with no argument at the call site, non-constant
   * arguments with no reaching definition.
   */
  public List<DdgEdge> buildParamEdges(
      List<DdgNode> nodes, List<DdgEdge> localEdges, List<CallTreeEdge> calls) {
    return List.copyOf(
        new LinkedHashSet<>(
            paramEdges(index(nodes), byId(nodes), byTarget(localEdges), pairs(calls))));
  }

  private List<DdgEdge> paramEdges(
      Index index,
      Map<String, DdgNode> nodeIndex,
      Map<String, List<DdgEdge>> localEdgesByTarget,
      Collection<CallPair> pairs) {
    List<DdgEdge> edges = new ArrayList<>();
    for (CallPair pair : pairs) {
      List<ParamTarget> paramTargets = index.paramTargets(pair.callee());
      for (DdgNode callSiteNode :
          index.callSites(pair.caller(), extractSubSignature(pair.callee()))) {
        for (ParamTarget target : paramTargets) {
          String argLocal = extractArgLocal(callSiteNode.stmt(), target.index());
          if (argLocal.isEmpty()) continue;
          // A constant has no reaching definition -- it is written inline at the call site -- so
          // the edge starts at the call site and carries the literal with it.
          if (isConstantArg(argLocal)) {
            edges.add(
                new DdgEdge(callSiteNode.id(), target.node().id(), new ConstParamEdge(argLocal)));
            continue;
          }
          String reachingDefId =
              findReachingDefId(callSiteNode.id(), argLocal, localEdgesByTarget, nodeIndex);
          if (reachingDefId.isEmpty()) continue;
          edges.add(new DdgEdge(reachingDefId, target.node().id(), new ParamEdge()));
        }
      }
    }
    return edges;
  }
}
