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

  // JSON envelope keys
  private static final String KEY_TRACE = "trace";
  private static final String KEY_REF_INDEX = "refIndex";
  private static final String KEY_CLASS = "class";
  private static final String KEY_METHOD = "method";
  private static final String KEY_METHOD_SIGNATURE = "methodSignature";
  private static final String KEY_BLOCKS = "blocks";
  private static final String KEY_EDGES = "edges";
  private static final String KEY_TRAPS = "traps";
  private static final String KEY_CHILDREN = "children";
  private static final String KEY_FROM_BLOCK = "fromBlock";
  private static final String KEY_TO_BLOCK = "toBlock";
  private static final String KEY_LABEL = "label";
  private static final String KEY_ID = "id";
  private static final String KEY_STMTS = "stmts";
  private static final String KEY_LINE = "line";

  // Edge labels for BRANCH nodes
  private static final String LABEL_TRUE = "T";
  private static final String LABEL_FALSE = "F";

  // Block ID prefix: stable IDs are B0, B1, ...
  private static final String BLOCK_ID_PREFIX = "B";

  // A BRANCH node has exactly this many outgoing edges
  private static final int BRANCH_EDGE_COUNT = 2;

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
      nodeIds.put(realNodes.get(i), BLOCK_ID_PREFIX + i);
    }

    List<Map<String, Object>> blocks =
        realNodes.stream().map(n -> buildBlock(nodeIds.get(n), n)).toList();

    List<Map<String, Object>> edges = new ArrayList<>();
    for (ControlFlowNode src : realNodes) {
      List<ControlFlowEdge> outgoing = new ArrayList<>(cfg.outgoingEdgesOf(src));
      // Spoon's ControlFlowEdge carries no true/false metadata.
      // JGraphT's DirectedPseudograph uses LinkedHashSet for edge sets, so
      // iteration order equals insertion order. Spoon inserts the true branch
      // first for BRANCH nodes. This is the only available heuristic.
      boolean isBranch = src.getKind() == BranchKind.BRANCH && outgoing.size() == BRANCH_EDGE_COUNT;
      for (int i = 0; i < outgoing.size(); i++) {
        ControlFlowNode tgt = outgoing.get(i).getTargetNode();
        if (!nodeIds.containsKey(tgt)) continue;
        Map<String, Object> edge = new LinkedHashMap<>();
        edge.put(KEY_FROM_BLOCK, nodeIds.get(src));
        edge.put(KEY_TO_BLOCK, nodeIds.get(tgt));
        if (isBranch) {
          edge.put(KEY_LABEL, i == 0 ? LABEL_TRUE : LABEL_FALSE);
        }
        edges.add(edge);
      }
    }

    Map<String, Object> trace = new LinkedHashMap<>();
    trace.put(KEY_CLASS, className);
    trace.put(KEY_METHOD, methodName);
    trace.put(KEY_METHOD_SIGNATURE, className + "." + methodName + "()");
    trace.put(KEY_BLOCKS, blocks);
    trace.put(KEY_EDGES, edges);
    trace.put(KEY_TRAPS, List.of());
    trace.put(KEY_CHILDREN, List.of());

    return Map.of(KEY_TRACE, trace, KEY_REF_INDEX, Map.of());
  }

  private static Map<String, Object> buildBlock(String id, ControlFlowNode node) {
    CtElement stmt = node.getStatement();
    List<Map<String, Object>> stmts = List.of();
    if (stmt != null && stmt.getPosition().isValidPosition()) {
      stmts = List.of(Map.of(KEY_LINE, stmt.getPosition().getLine()));
    }
    return Map.of(KEY_ID, id, KEY_STMTS, stmts);
  }
}
