package tools.bytecode;

import java.util.*;

public class TraceIntraSlicer {

  @SuppressWarnings("unchecked")
  public Map<String, Object> slice(
      Map<String, Object> envelope, String targetClass, int fromLine, int toLine) {
    Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
    Map<String, Object> sliced = sliceNode(trace, targetClass, fromLine, toLine);
    Map<String, Object> result = new LinkedHashMap<>(envelope);
    result.put("trace", sliced);
    result.put(
        "sliceParams", Map.of("fromLine", fromLine, "toLine", toLine, "targetClass", targetClass));
    return result;
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> sliceNode(
      Map<String, Object> node, String targetClass, int fromLine, int toLine) {
    String nodeClass = (String) node.get("class");
    if (targetClass.equals(nodeClass)) {
      return applyIntraSlice(node, fromLine, toLine);
    }
    List<Map<String, Object>> children =
        (List<Map<String, Object>>) node.getOrDefault("children", List.of());
    List<Map<String, Object>> slicedChildren =
        children.stream().map(c -> sliceNode(c, targetClass, fromLine, toLine)).toList();
    Map<String, Object> result = new LinkedHashMap<>(node);
    result.put("children", slicedChildren);
    return result;
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> applyIntraSlice(Map<String, Object> node, int fromLine, int toLine) {
    List<Map<String, Object>> blocks =
        (List<Map<String, Object>>) node.getOrDefault("blocks", List.of());
    List<Map<String, Object>> edges =
        (List<Map<String, Object>>) node.getOrDefault("edges", List.of());

    Set<String> startBlocks = blocksContainingLine(blocks, fromLine);
    Set<String> endBlocks = blocksContainingLine(blocks, toLine);
    if (startBlocks.isEmpty()) startBlocks = Set.of(firstBlockId(blocks));
    if (endBlocks.isEmpty()) endBlocks = Set.of(lastBlockId(blocks));

    List<Map<String, Object>> cfEdges =
        edges.stream().filter(e -> !"drilldown".equals(e.get("kind"))).toList();
    Set<String> forward = forwardReachable(startBlocks, cfEdges);
    Set<String> backward = backwardReachable(endBlocks, cfEdges);
    Set<String> keep = new HashSet<>(forward);
    keep.retainAll(backward);
    if (keep.isEmpty()) keep.addAll(startBlocks);

    Set<String> finalKeep = keep;
    List<Map<String, Object>> filteredBlocks =
        blocks.stream().filter(b -> finalKeep.contains(b.get("id"))).toList();
    List<Map<String, Object>> filteredEdges =
        edges.stream()
            .filter(
                e ->
                    "drilldown".equals(e.get("kind"))
                        ? finalKeep.contains(e.get("fromBlock"))
                        : finalKeep.contains(e.get("fromBlock"))
                            && finalKeep.contains(e.get("toBlock")))
            .toList();

    Map<String, Object> result = new LinkedHashMap<>(node);
    result.put("blocks", filteredBlocks);
    result.put("edges", filteredEdges);
    return result;
  }

  @SuppressWarnings("unchecked")
  private Set<String> blocksContainingLine(List<Map<String, Object>> blocks, int line) {
    Set<String> result = new HashSet<>();
    for (var block : blocks) {
      List<Map<String, Object>> stmts =
          (List<Map<String, Object>>) block.getOrDefault("stmts", List.of());
      boolean contains =
          stmts.stream()
              .anyMatch(
                  s -> {
                    Object l = s.get("line");
                    return l instanceof Number n && n.intValue() == line;
                  });
      if (contains) result.add((String) block.get("id"));
    }
    return result;
  }

  private Set<String> forwardReachable(Set<String> start, List<Map<String, Object>> edges) {
    Set<String> visited = new HashSet<>(start);
    Deque<String> queue = new ArrayDeque<>(start);
    while (!queue.isEmpty()) {
      String current = queue.poll();
      for (var edge : edges) {
        if (current.equals(edge.get("fromBlock"))) {
          String to = (String) edge.get("toBlock");
          if (visited.add(to)) queue.add(to);
        }
      }
    }
    return visited;
  }

  private Set<String> backwardReachable(Set<String> end, List<Map<String, Object>> edges) {
    Set<String> visited = new HashSet<>(end);
    Deque<String> queue = new ArrayDeque<>(end);
    while (!queue.isEmpty()) {
      String current = queue.poll();
      for (var edge : edges) {
        if (current.equals(edge.get("toBlock"))) {
          String from = (String) edge.get("fromBlock");
          if (visited.add(from)) queue.add(from);
        }
      }
    }
    return visited;
  }

  private String firstBlockId(List<Map<String, Object>> blocks) {
    return blocks.isEmpty() ? "" : (String) blocks.get(0).get("id");
  }

  private String lastBlockId(List<Map<String, Object>> blocks) {
    return blocks.isEmpty() ? "" : (String) blocks.get(blocks.size() - 1).get("id");
  }
}
