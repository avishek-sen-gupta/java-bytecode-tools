package tools.bytecode.cfg;

import fr.inria.controlflow.BranchKind;
import fr.inria.controlflow.ControlFlowEdge;
import fr.inria.controlflow.ControlFlowGraph;
import fr.inria.controlflow.ControlFlowNode;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import spoon.reflect.declaration.CtElement;

/** Translates a Spoon ControlFlowGraph into an xtrace-compatible Map envelope. */
public class SourceCfgAdapter {

  private static final Set<BranchKind> SYNTHETIC =
      Set.of(
          BranchKind.BEGIN,
          BranchKind.EXIT,
          BranchKind.CONVERGE,
          BranchKind.BLOCK_BEGIN,
          BranchKind.BLOCK_END);

  private SourceCfgAdapter() {}

  /**
   * Adapt a Spoon CFG to the xtrace JSON envelope: {@code {"trace": {class, method, blocks, edges,
   * traps, children}, "refIndex": {}}}
   *
   * <p>Synthetic nodes (BEGIN, EXIT, CONVERGE, BLOCK_BEGIN, BLOCK_END) are skipped. Each real node
   * becomes a single-statement block. BRANCH nodes with exactly 2 outgoing edges get "T"/"F"
   * labels.
   */
  public static Map<String, Object> adapt(
      ControlFlowGraph cfg, String className, String methodName) {
    cfg.simplify();

    // Collect real nodes in a stable order
    List<ControlFlowNode> realNodes =
        cfg.vertexSet().stream()
            .filter(n -> !SYNTHETIC.contains(n.getKind()))
            .filter(n -> n.getStatement() != null)
            .toList();

    // Assign stable IDs: B0, B1, ...
    Map<ControlFlowNode, String> nodeIds = new LinkedHashMap<>();
    for (int i = 0; i < realNodes.size(); i++) {
      nodeIds.put(realNodes.get(i), "B" + i);
    }

    List<Map<String, Object>> blocks =
        realNodes.stream().map(n -> buildBlock(nodeIds.get(n), n)).toList();

    List<Map<String, Object>> edges = new ArrayList<>();
    for (ControlFlowNode src : realNodes) {
      List<ControlFlowEdge> outgoing = new ArrayList<>(cfg.outgoingEdgesOf(src));
      boolean isBranch = src.getKind() == BranchKind.BRANCH && outgoing.size() == 2;
      for (int i = 0; i < outgoing.size(); i++) {
        ControlFlowNode tgt = outgoing.get(i).getTargetNode();
        if (!nodeIds.containsKey(tgt)) continue;
        Map<String, Object> edge = new LinkedHashMap<>();
        edge.put("fromBlock", nodeIds.get(src));
        edge.put("toBlock", nodeIds.get(tgt));
        if (isBranch) {
          edge.put("label", i == 0 ? "T" : "F");
        }
        edges.add(edge);
      }
    }

    Map<String, Object> trace = new LinkedHashMap<>();
    trace.put("class", className);
    trace.put("method", methodName);
    trace.put("methodSignature", className + "." + methodName + "()");
    trace.put("blocks", blocks);
    trace.put("edges", edges);
    trace.put("traps", List.of());
    trace.put("children", List.of());

    return Map.of("trace", trace, "refIndex", Map.of());
  }

  private static Map<String, Object> buildBlock(String id, ControlFlowNode node) {
    CtElement stmt = node.getStatement();
    List<Map<String, Object>> stmts = List.of();
    if (stmt != null && stmt.getPosition().isValidPosition()) {
      stmts = List.of(Map.of("line", stmt.getPosition().getLine()));
    }
    return Map.of("id", id, "stmts", stmts);
  }
}
