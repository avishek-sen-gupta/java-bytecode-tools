package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;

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

    Map<String, CallTreeNode> nodes = new LinkedHashMap<>();
    nodes.putAll((Map<String, CallTreeNode>) rev.get("nodes"));
    nodes.putAll((Map<String, CallTreeNode>) fw.get("nodes"));

    List<CallTreeEdge> calls = new ArrayList<>();
    Set<String> seen = new HashSet<>();
    for (CallTreeEdge call : (List<CallTreeEdge>) rev.get("calls")) {
      if (seen.add(call.fromSig() + "->" + call.to())) calls.add(call);
    }
    for (CallTreeEdge call : (List<CallTreeEdge>) fw.get("calls")) {
      if (seen.add(call.fromSig() + "->" + call.to())) calls.add(call);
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
