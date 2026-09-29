package org.mojo.tools.bytecode;

import java.util.*;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.artifact.*;
import org.mojo.tools.bytecode.output.*;

public class DdgSliceBuilder {

  public DdgSlice build(Artifact artifact, String methodSig, String localVar) {
    return build(artifact, methodSig, localVar, false);
  }

  /**
   * @param resolveReceiverTypes when true, a call site reached backward whose incoming ReturnEdges
   *     fan out across more than one declaring class (a polymorphic/interface dispatch CHA could
   *     not narrow) is pruned to the confirmed implementor(s) by tracing the call's own receiver
   *     back to its allocation site, via {@link #resolveReceiverTypes}. When that trace cannot
   *     fully resolve the receiver, every original candidate is kept, exactly as when this flag is
   *     false — nothing is ever dropped without a confirmed replacement for it.
   */
  public DdgSlice build(
      Artifact artifact, String methodSig, String localVar, boolean resolveReceiverTypes) {
    Map<String, DdgNode> nodeIndex = buildNodeIndex(artifact.ddg().nodes());

    List<SliceNode> resultNodes = new ArrayList<>();
    List<SliceEdge> resultEdges = new ArrayList<>();
    Set<String> visited = new HashSet<>();
    Deque<WorklistItem> worklist = new ArrayDeque<>();
    // nodeId -> the literal that reached it. Recorded for provenance, never expanded: once the
    // traced value IS a literal, nothing upstream can influence it. Deliberately NOT added to
    // `visited`, so a node reachable by another edge still expands when reached that way.
    Map<String, String> terminals = new LinkedHashMap<>();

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

      List<DdgEdge> incoming = incomingEdges(artifact.ddg().edges(), item.nodeId());
      String confidence = null;
      if (resolveReceiverTypes && isReturnEdgeFanOut(incoming, nodeIndex)) {
        String receiver = receiverLocalOf(ddgNode);
        ReceiverResolution resolution =
            receiver == null ? null : resolveReceiverTypes(artifact, ddgNode.method(), receiver);
        if (resolution != null
            && !resolution.confirmedTypes().isEmpty()
            && !resolution.hasUnresolvedGap()) {
          incoming =
              incoming.stream()
                  .filter(
                      e ->
                          !(e.edgeInfo() instanceof ReturnEdge)
                              || resolution
                                  .confirmedTypes()
                                  .contains(declaringClassOf(nodeIndex.get(e.from()).method())))
                  .toList();
          confidence = "confirmed";
        } else {
          confidence = "possible";
        }
      }

      resultNodes.add(buildResultNode(ddgNode, item.localVar(), confidence));

      // Intra-method and cross-method: walk backward along LOCAL and HEAP edges
      for (DdgEdge edge : incoming) {
        DdgNode fromNode = nodeIndex.get(edge.from());
        if (fromNode == null) continue;

        // A local used solely as a base or receiver carries identity, not value. The defined value
        // does depend on which object produced it, so this edge is correct dataflow -- it is simply
        // not an answer to "what value reached this", which is the question a slice is asked.
        if (edge.edgeInfo() instanceof LocalEdge
            && ddgNode.baseOnlyLocals().contains(fromNode.definedLocal())) {
          continue;
        }

        resultEdges.add(
            buildEdge(
                edge.from(), fromNode.method(), item.nodeId(), ddgNode.method(), edge.edgeInfo()));

        if (edge.edgeInfo() instanceof ConstParamEdge cpe) {
          terminals.put(edge.from(), cpe.value());
          continue;
        }

        String fromLocal;
        if (edge.edgeInfo() instanceof HeapEdge) {
          fromLocal = extractFieldWriteRhs(fromNode.stmt());
        } else if (edge.edgeInfo() instanceof ReturnEdge) {
          fromLocal = extractReturnedLocal(fromNode.stmt());
        } else {
          fromLocal = extractDefinedLocal(fromNode.stmt());
        }

        worklist.add(new WorklistItem(edge.from(), fromLocal));
      }
    }

    terminals.forEach(
        (nodeId, literal) -> {
          if (visited.contains(nodeId)) return;
          DdgNode node = nodeIndex.get(nodeId);
          if (node != null) resultNodes.add(buildResultNode(node, literal, null));
        });

    return new DdgSlice(new SliceSeed(methodSig, localVar), resultNodes, resultEdges);
  }

  /** True when incoming carries ReturnEdges from more than one distinct declaring class. */
  private boolean isReturnEdgeFanOut(List<DdgEdge> incoming, Map<String, DdgNode> nodeIndex) {
    long distinctClasses =
        incoming.stream()
            .filter(e -> e.edgeInfo() instanceof ReturnEdge)
            .map(e -> nodeIndex.get(e.from()))
            .filter(Objects::nonNull)
            .map(n -> declaringClassOf(n.method()))
            .distinct()
            .count();
    return distinctClasses > 1;
  }

  private String declaringClassOf(String methodSig) {
    int colon = methodSig.indexOf(':');
    return colon > 0 ? methodSig.substring(1, colon).trim() : methodSig;
  }

  private String receiverLocalOf(DdgNode node) {
    Map<String, Object> invoke = node.invokeExpr();
    if (invoke == null) return null;
    Object base = invoke.get("base");
    if (!(base instanceof Map<?, ?> baseMap)) return null;
    Object name = baseMap.get("name");
    return name instanceof String s ? s : null;
  }

  /**
   * Backward-trace localVar's reaching definitions to their concrete allocation sites ({@code
   * new_expr} rightOps), following the same PARAM/LOCAL/RETURN/HEAP edges {@link #build} does. Used
   * to resolve a polymorphic call's receiver to the one or few classes it can actually be, given
   * the specific calling context already captured in this artifact's DDG -- see the interface
   * dispatch fan-out this exists to prune.
   *
   * <p>A leaf (a reached node with no further incoming edge) confirms a type when its rightOp is a
   * {@code new_expr}; any other leaf shape (a heap load, an unbound parameter, a constant) is a gap
   * this cannot see past, and is reported rather than guessed at.
   */
  public ReceiverResolution resolveReceiverTypes(
      Artifact artifact, String methodSig, String localVar) {
    Map<String, DdgNode> nodeIndex = buildNodeIndex(artifact.ddg().nodes());
    Set<String> confirmedTypes = new LinkedHashSet<>();
    boolean[] hasUnresolvedGap = {false};
    Set<String> visited = new HashSet<>();
    Deque<WorklistItem> worklist = new ArrayDeque<>();

    nodeIndex.values().stream()
        .filter(n -> n.method().equals(methodSig))
        .filter(n -> isDefinitionOf(n.stmt(), localVar))
        .map(n -> new WorklistItem(n.id(), localVar))
        .forEach(worklist::add);

    if (worklist.isEmpty()) {
      // No reaching definition at all in this artifact -- nothing to say about the type.
      return new ReceiverResolution(Set.of(), true);
    }

    while (!worklist.isEmpty()) {
      WorklistItem item = worklist.poll();
      if (!visited.add(item.nodeId())) continue;

      DdgNode ddgNode = nodeIndex.get(item.nodeId());
      if (ddgNode == null) continue;

      List<DdgEdge> incoming = incomingEdges(artifact.ddg().edges(), item.nodeId());
      if (incoming.isEmpty()) {
        Map<String, Object> rightOp = ddgNode.rightOp();
        if (rightOp != null && "new_expr".equals(rightOp.get("kind"))) {
          confirmedTypes.add((String) rightOp.get("type"));
        } else {
          hasUnresolvedGap[0] = true;
        }
        continue;
      }

      for (DdgEdge edge : incoming) {
        DdgNode fromNode = nodeIndex.get(edge.from());
        if (fromNode == null) continue;

        String fromLocal;
        if (edge.edgeInfo() instanceof HeapEdge) {
          fromLocal = extractFieldWriteRhs(fromNode.stmt());
        } else if (edge.edgeInfo() instanceof ReturnEdge) {
          fromLocal = extractReturnedLocal(fromNode.stmt());
        } else if (edge.edgeInfo() instanceof ConstParamEdge) {
          // A literal can never be an object's allocation site -- this branch of the
          // receiver's origin is a gap, not a type.
          hasUnresolvedGap[0] = true;
          continue;
        } else {
          fromLocal = extractDefinedLocal(fromNode.stmt());
        }
        worklist.add(new WorklistItem(edge.from(), fromLocal));
      }
    }

    return new ReceiverResolution(Set.copyOf(confirmedTypes), hasUnresolvedGap[0]);
  }

  /**
   * @param confirmedTypes concrete classes provably reachable from the traced local's origin
   * @param hasUnresolvedGap true when some branch of the trace bottomed out at something other than
   *     an allocation site (a heap load, an unbound parameter, a literal) -- confirmedTypes may
   *     still be non-empty in that case; it is a partial, not a false, answer
   */
  public record ReceiverResolution(Set<String> confirmedTypes, boolean hasUnresolvedGap) {}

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
    return buildResultNode(node, localVar, null);
  }

  private SliceNode buildResultNode(DdgNode node, String localVar, String dispatchConfidence) {
    return new SliceNode(
        node.method(),
        node.stmtId(),
        node.stmt(),
        localVar,
        node.line(),
        node.kind().name(),
        dispatchConfidence);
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
