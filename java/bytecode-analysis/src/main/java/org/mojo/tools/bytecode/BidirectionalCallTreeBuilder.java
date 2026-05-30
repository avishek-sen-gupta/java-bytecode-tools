package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

public class BidirectionalCallTreeBuilder {

  private final BytecodeTracer tracer;

  public BidirectionalCallTreeBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
  }

  public Map<String, Object> build(String seedMethodSig) {
    return build(seedMethodSig, 0, 0);
  }

  @SuppressWarnings("unchecked")
  public Map<String, Object> build(String seedMethodSig, int maxDepth, int maxChains) {
    String seedClass = extractClassName(seedMethodSig);
    String seedMethod = extractMethodName(seedMethodSig);

    Map<String, Object> rev =
        new ReverseCallTreeBuilder(tracer)
            .build(seedClass, seedMethod, null, maxDepth, maxChains, 0);
    Map<String, Object> fw =
        new ForwardCallTreeBuilder(tracer).build(seedClass, seedMethod, List.of(), maxDepth);

    Map<String, Object> nodes = new LinkedHashMap<>();
    nodes.putAll((Map<String, Object>) rev.get("nodes"));
    nodes.putAll((Map<String, Object>) fw.get("nodes"));

    List<Map<String, Object>> calls = new ArrayList<>();
    Set<String> seen = new HashSet<>();
    for (Map<String, Object> call : (List<Map<String, Object>>) rev.get("calls")) {
      if (seen.add(call.get("from") + "->" + call.get("to"))) calls.add(call);
    }
    for (Map<String, Object> call : (List<Map<String, Object>>) fw.get("calls")) {
      if (seen.add(call.get("from") + "->" + call.get("to"))) calls.add(call);
    }

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "bidirectional-calltree");
    metadata.put("seed", seedMethodSig);

    return Map.of("nodes", nodes, "calls", calls, "metadata", metadata);
  }

  private static String extractClassName(String sig) {
    return sig.substring(1, sig.indexOf(':'));
  }

  private static String extractMethodName(String sig) {
    return sig.substring(sig.lastIndexOf(' ') + 1, sig.indexOf('('));
  }
}
