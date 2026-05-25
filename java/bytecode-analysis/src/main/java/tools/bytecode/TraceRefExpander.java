package tools.bytecode;

import java.util.*;

public class TraceRefExpander {

  @SuppressWarnings("unchecked")
  public Map<String, Object> expand(Map<String, Object> envelope) {
    Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
    Map<String, Object> index = (Map<String, Object>) envelope.getOrDefault("refIndex", Map.of());
    Map<String, Object> expanded = expandNode(trace, index, Set.of());
    Map<String, Object> result = new LinkedHashMap<>(envelope);
    result.put("trace", expanded);
    result.put("refIndex", Map.of());
    return result;
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> expandNode(
      Map<String, Object> node, Map<String, Object> index, Set<String> onPath) {
    String sig = (String) node.get("methodSignature");
    boolean isRef = Boolean.TRUE.equals(node.get("ref"));

    if (isRef && sig != null && index.containsKey(sig) && !onPath.contains(sig)) {
      Map<String, Object> fullBody = (Map<String, Object>) index.get(sig);
      Set<String> newPath = new HashSet<>(onPath);
      newPath.add(sig);
      return expandNode(fullBody, index, newPath);
    }

    List<Map<String, Object>> children =
        (List<Map<String, Object>>) node.getOrDefault("children", List.of());
    Set<String> childPath =
        sig != null
            ? new HashSet<>(onPath) {
              {
                add(sig);
              }
            }
            : onPath;
    List<Map<String, Object>> expandedChildren =
        children.stream().map(child -> expandNode(child, index, childPath)).toList();

    Map<String, Object> result = new LinkedHashMap<>(node);
    result.remove("ref");
    result.put("children", expandedChildren);
    return result;
  }
}
