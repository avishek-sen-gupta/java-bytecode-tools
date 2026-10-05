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
        .filter(n -> definesLocal(n, localVar))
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

        resultEdges.add(buildEdge(fromNode, ddgNode, edge.edgeInfo()));

        if (edge.edgeInfo() instanceof ConstParamEdge cpe) {
          terminals.put(edge.from(), cpe.value());
          continue;
        }

        worklist.add(new WorklistItem(edge.from(), tracedLocalAt(fromNode, edge.edgeInfo())));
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
    return SootSignatureParser.declaringClass(methodSig);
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
        .filter(n -> definesLocal(n, localVar))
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

        if (edge.edgeInfo() instanceof ConstParamEdge) {
          // A literal can never be an object's allocation site -- this branch of the
          // receiver's origin is a gap, not a type.
          hasUnresolvedGap[0] = true;
          continue;
        }
        worklist.add(new WorklistItem(edge.from(), tracedLocalAt(fromNode, edge.edgeInfo())));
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

  /**
   * Whether this node assigns {@code localVar}, read off the field the producer derived from the
   * AST.
   *
   * <p>A bare seed name also matches an SSA-renamed definition: {@code value} matches {@code
   * value#3}. That rule now lives in one place instead of being re-derived wherever a statement was
   * sliced apart.
   */
  private boolean definesLocal(DdgNode node, String localVar) {
    String defined = node.definedLocal();
    if (defined.isEmpty()) return false;
    if (defined.equals(localVar)) return true;
    return isSsaRenameOf(defined, localVar);
  }

  /**
   * Whether {@code defined} is {@code localVar} under an SSA rename, i.e. {@code value#3} for a
   * seed of {@code value}.
   *
   * <p>The suffix must be digits. Matching on the {@code '#'} alone cannot tell a rename from any
   * other local whose name merely starts with the seed and a {@code '#'}, and this codebase has no
   * other source of truth for which of the two it is looking at.
   *
   * <p>The offset must be positive, not merely non-negative: SootUp emits synthetics named {@code
   * #l0}, where the {@code '#'} is the first character of the name rather than a separator, and a
   * seed of {@code l0} must not reach them.
   */
  private boolean isSsaRenameOf(String defined, String localVar) {
    int separator = defined.indexOf('#');
    if (separator <= 0 || !defined.substring(0, separator).equals(localVar)) return false;
    String version = defined.substring(separator + 1);
    return !version.isEmpty() && version.chars().allMatch(Character::isDigit);
  }

  /**
   * The local to keep tracking once the walk steps back across {@code edgeInfo} onto {@code node}.
   *
   * <p>A HEAP edge lands on the field write, where the value is its right-hand operand; a RETURN
   * edge lands on the return, where it is the returned operand; anything else lands on a definition
   * of the local itself. Every case reads a typed operand, never the rendered statement.
   */
  private String tracedLocalAt(DdgNode node, EdgeInfo edgeInfo) {
    if (edgeInfo instanceof HeapEdge) return localNameOf(node.rightOp());
    if (edgeInfo instanceof ReturnEdge) return localNameOf(node.returnOp());
    return node.definedLocal();
  }

  /** The local an operand names, or "" when it names something that is not a local. */
  private String localNameOf(Map<String, Object> operand) {
    if (operand == null || !"local".equals(operand.get("kind"))) return "";
    return operand.get("name") instanceof String name ? name : "";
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
        dispatchConfidence,
        constantOf(node));
  }

  /** The node's value operand when it is a literal, else null. */
  private Map<String, Object> constantOf(DdgNode node) {
    Map<String, Object> value = node.kind() == StmtKind.RETURN ? node.returnOp() : node.rightOp();
    return value != null && InterProcEdgeBuilder.isConstantOperand(value) ? value : null;
  }

  /** {@code stmtId} is the id component the node already carries, so it is read, not re-split. */
  private SliceEdge buildEdge(DdgNode from, DdgNode to, EdgeInfo edgeInfo) {
    String kind = edgeInfo.kindName();
    String field = edgeInfo instanceof HeapEdge he ? he.field() : null;
    String value = edgeInfo instanceof ConstParamEdge cpe ? cpe.value() : null;
    return new SliceEdge(
        new SliceEndpoint(from.method(), from.stmtId()),
        new SliceEndpoint(to.method(), to.stmtId()),
        new SliceEdgeInfo(kind, field, value));
  }

  private record WorklistItem(String nodeId, String localVar) {}
}
