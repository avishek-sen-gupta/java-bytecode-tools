package org.mojo.tools.bytecode;

import java.util.*;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.artifact.*;
import org.mojo.tools.bytecode.output.*;

public class DdgSliceBuilder {

  public DdgSlice build(Artifact artifact, String methodSig, String localVar) {
    Map<String, DdgNode> nodeIndex = buildNodeIndex(artifact.ddg().nodes());

    List<SliceNode> resultNodes = new ArrayList<>();
    List<SliceEdge> resultEdges = new ArrayList<>();
    Set<String> visited = new HashSet<>();
    Deque<WorklistItem> worklist = new ArrayDeque<>();

    // Seed: find nodes in methodSig that define localVar
    nodeIndex.values().stream()
        .filter(n -> n.method().equals(methodSig))
        .filter(n -> isDefinitionOf(n.stmt(), localVar))
        .map(n -> new WorklistItem(n.id(), localVar))
        .forEach(worklist::add);

    while (!worklist.isEmpty()) {
      WorklistItem item = worklist.poll();
      if (!visited.add(item.nodeId())) continue;

      DdgNode ddgNode = nodeIndex.get(item.nodeId());
      if (ddgNode == null) continue;

      resultNodes.add(buildResultNode(ddgNode, item.localVar()));

      // Intra-method and cross-method: walk backward along LOCAL and HEAP edges
      for (DdgEdge edge : incomingEdges(artifact.ddg().edges(), item.nodeId())) {
        DdgNode fromNode = nodeIndex.get(edge.from());
        if (fromNode == null) continue;

        String fromLocal;
        if (edge.edgeInfo() instanceof HeapEdge) {
          fromLocal = extractFieldWriteRhs(fromNode.stmt());
        } else if (edge.edgeInfo() instanceof ReturnEdge) {
          fromLocal = extractReturnedLocal(fromNode.stmt());
        } else if (edge.edgeInfo() instanceof ConstParamEdge cpe) {
          // The flow stops here: the value is the literal at the call site, not a local.
          fromLocal = cpe.value();
        } else {
          fromLocal = extractDefinedLocal(fromNode.stmt());
        }

        resultEdges.add(
            buildEdge(
                edge.from(), fromNode.method(), item.nodeId(), ddgNode.method(), edge.edgeInfo()));
        worklist.add(new WorklistItem(edge.from(), fromLocal));
      }
    }

    return new DdgSlice(new SliceSeed(methodSig, localVar), resultNodes, resultEdges);
  }

  private Map<String, DdgNode> buildNodeIndex(List<DdgNode> nodes) {
    return nodes.stream().collect(Collectors.toMap(DdgNode::id, n -> n));
  }

  private List<DdgEdge> incomingEdges(List<DdgEdge> edges, String nodeId) {
    return edges.stream().filter(e -> nodeId.equals(e.to())).toList();
  }

  private boolean isDefinitionOf(String stmt, String localVar) {
    if (stmt.startsWith(localVar + " = ") || stmt.startsWith(localVar + " := ")) return true;
    // Match bare name against SSA-renamed LHS: "varName#N = ..." matches "varName"
    int eq = stmt.indexOf(" = ");
    int id = stmt.indexOf(" := ");
    int cut = (id >= 0 && (eq < 0 || id < eq)) ? id : eq;
    if (cut < 0) return false;
    String lhs = stmt.substring(0, cut);
    int hash = lhs.indexOf('#');
    return hash > 0 && lhs.substring(0, hash).equals(localVar);
  }

  private String extractDefinedLocal(String stmt) {
    int eq = stmt.indexOf(" = ");
    int id = stmt.indexOf(" := ");
    int cut = (id >= 0 && (eq < 0 || id < eq)) ? id : eq;
    return cut >= 0 ? stmt.substring(0, cut) : stmt;
  }

  private String extractFieldWriteRhs(String stmt) {
    // "obj.<C: T f> = val" -> "val"
    int eq = stmt.lastIndexOf(" = ");
    return eq >= 0 ? stmt.substring(eq + 3).trim() : "";
  }

  private String extractReturnedLocal(String stmt) {
    String trimmed = stmt.trim();
    if (!trimmed.startsWith("return ")) return "";
    return trimmed.substring("return ".length()).trim();
  }

  private SliceNode buildResultNode(DdgNode node, String localVar) {
    return new SliceNode(
        node.method(), node.stmtId(), node.stmt(), localVar, node.line(), node.kind().name());
  }

  private SliceEdge buildEdge(
      String fromId, String fromMethod, String toId, String toMethod, EdgeInfo edgeInfo) {
    String kind = edgeInfo.kindName();
    String field = edgeInfo instanceof HeapEdge he ? he.field() : null;
    String value = edgeInfo instanceof ConstParamEdge cpe ? cpe.value() : null;
    return new SliceEdge(
        new SliceEndpoint(fromMethod, extractLocalId(fromId)),
        new SliceEndpoint(toMethod, extractLocalId(toId)),
        new SliceEdgeInfo(kind, field, value));
  }

  private String extractLocalId(String compoundId) {
    int hash = compoundId.lastIndexOf('#');
    return hash >= 0 ? compoundId.substring(hash + 1) : compoundId;
  }

  private record WorklistItem(String nodeId, String localVar) {}
}
