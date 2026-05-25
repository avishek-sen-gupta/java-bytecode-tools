package tools.bytecode;

import java.util.*;

public class TraceInterSlicer {

  @SuppressWarnings("unchecked")
  public Map<String, Object> slice(Map<String, Object> envelope, String toClass, int toLine) {
    Map<String, Object> trace = (Map<String, Object>) envelope.get("trace");
    Map<String, Object> refIndex =
        (Map<String, Object>) envelope.getOrDefault("refIndex", Map.of());

    Map<String, Object> found = findSubtree(trace, toClass, toLine);
    Map<String, Object> sliceTrace = found != null ? found : trace;

    Map<String, Object> result = new LinkedHashMap<>(envelope);
    result.put("trace", sliceTrace);
    result.put("sliceParams", buildParams(toClass, toLine));
    Set<String> refs = collectRefSigs(sliceTrace);
    Map<String, Object> filteredIndex = new LinkedHashMap<>();
    refs.forEach(
        sig -> {
          if (refIndex.containsKey(sig)) filteredIndex.put(sig, refIndex.get(sig));
        });
    result.put("refIndex", filteredIndex);
    return result;
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> findSubtree(Map<String, Object> node, String toClass, int toLine) {
    if (matches(node, toClass, toLine)) return node;
    List<Map<String, Object>> children =
        (List<Map<String, Object>>) node.getOrDefault("children", List.of());
    for (var child : children) {
      Map<String, Object> found = findSubtree(child, toClass, toLine);
      if (found != null) return found;
    }
    return null;
  }

  private boolean matches(Map<String, Object> node, String toClass, int toLine) {
    String nodeClass = (String) node.get("class");
    if (!toClass.equals(nodeClass)) return false;
    if (toLine <= 0) return true;
    Object lineStart = node.get("lineStart");
    Object lineEnd = node.get("lineEnd");
    if (lineStart instanceof Number s && lineEnd instanceof Number e) {
      return toLine >= s.intValue() && toLine <= e.intValue();
    }
    return true;
  }

  @SuppressWarnings("unchecked")
  private Set<String> collectRefSigs(Map<String, Object> node) {
    Set<String> sigs = new HashSet<>();
    if (Boolean.TRUE.equals(node.get("ref"))) {
      String sig = (String) node.get("methodSignature");
      if (sig != null) sigs.add(sig);
    }
    List<Map<String, Object>> children =
        (List<Map<String, Object>>) node.getOrDefault("children", List.of());
    children.forEach(c -> sigs.addAll(collectRefSigs(c)));
    return sigs;
  }

  private Map<String, Object> buildParams(String toClass, int toLine) {
    Map<String, Object> p = new LinkedHashMap<>();
    p.put("toClass", toClass);
    if (toLine > 0) p.put("toLine", toLine);
    return p;
  }
}
