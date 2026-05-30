package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.mojo.tools.bytecode.artifact.Artifact;
import org.mojo.tools.bytecode.artifact.CalltreeEdge;
import org.mojo.tools.bytecode.artifact.CalltreeGraph;
import org.mojo.tools.bytecode.artifact.CalltreeNode;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgGraph;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.ReflectiveTypeResolver;
import org.mojo.tools.bytecode.artifact.SootSignatureParser;
import org.mojo.tools.bytecode.output.CallTree;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;
import sootup.core.model.SootMethod;

public class DdgInterCfgArtifactBuilder {

  private final BytecodeTracer tracer;
  private final FieldDepEnricher enricher;
  private final ReflectiveTypeResolver typeResolver;

  public DdgInterCfgArtifactBuilder(
      BytecodeTracer tracer, FieldDepEnricher enricher, ReflectiveTypeResolver typeResolver) {
    this.tracer = tracer;
    this.enricher = enricher;
    this.typeResolver = typeResolver;
  }

  public DdgInterCfgArtifactBuilder(BytecodeTracer tracer) {
    this(tracer, null, null);
  }

  public Artifact build(CallTree input) {
    Map<String, CallTreeNode> nodes = input.nodes();
    if (nodes == null) throw new IllegalArgumentException("Missing 'nodes' in input");
    if (nodes.isEmpty()) throw new IllegalArgumentException("'nodes' must not be empty");

    Map<String, Object> inputMetadata = input.metadata() != null ? input.metadata() : Map.of();
    String root = (String) inputMetadata.getOrDefault("root", "");
    String inputTool = (String) inputMetadata.getOrDefault("tool", "");

    Map<String, String> metadata = new java.util.LinkedHashMap<>();
    metadata.put("root", root);
    metadata.put("tool", "ddg-inter-cfg");
    if (!inputTool.isEmpty()) {
      metadata.put("inputTool", inputTool);
    }

    List<CallTreeEdge> calls = input.calls() != null ? input.calls() : List.of();

    // Build calltree
    List<CalltreeNode> calltreeNodes = new ArrayList<>();
    for (Map.Entry<String, CallTreeNode> entry : nodes.entrySet()) {
      String sig = entry.getKey();
      CallTreeNode nodeInfo = entry.getValue();
      String className = nodeInfo.className() != null ? nodeInfo.className() : "";
      String methodName = nodeInfo.method() != null ? nodeInfo.method() : "";

      ReflectiveTypeResolver.MethodTypes methodTypes =
          typeResolver != null
              ? typeResolver.resolveMethod(
                  className, methodName, SootSignatureParser.erasedParamTypes(sig))
              : null;

      calltreeNodes.add(
          new CalltreeNode(
              sig,
              className,
              methodName,
              methodTypes != null ? methodTypes.returnType() : null,
              methodTypes != null ? methodTypes.paramTypes() : List.of()));
    }
    List<CalltreeEdge> calltreeEdges =
        calls.stream().map(call -> new CalltreeEdge(call.fromSig(), call.to())).toList();
    CalltreeGraph calltree = new CalltreeGraph(calltreeNodes, calltreeEdges);

    // Build DDG: global flat lists across all methods
    List<DdgNode> ddgNodes = new ArrayList<>();
    List<DdgEdge> ddgEdges = new ArrayList<>();

    DdgInterCfgMethodGraphBuilder methodBuilder =
        new DdgInterCfgMethodGraphBuilder(tracer.getStmtAnalyzer());
    for (String sig : nodes.keySet()) {
      SootMethod method = tracer.resolveMethod(sig);
      if (!method.hasBody()) continue; // interface / abstract — no DDG nodes to emit
      DdgInterCfgMethodGraphBuilder.MethodDdgPayload payload = methodBuilder.build(method, sig);
      ddgNodes.addAll(payload.nodes());
      ddgEdges.addAll(payload.edges());
    }

    // Inter-procedural edges: PARAM + RETURN
    InterProcEdgeBuilder interProcBuilder = new InterProcEdgeBuilder();
    List<DdgEdge> interProcEdges = interProcBuilder.build(ddgNodes, ddgEdges, calls);
    ddgEdges.addAll(interProcEdges);

    Set<String> inScopeMethodSigs = new HashSet<>(nodes.keySet());
    DdgGraph rawDdg = new DdgGraph(ddgNodes, ddgEdges);
    DdgGraph enrichedDdg = enricher != null ? enricher.enrich(rawDdg, inScopeMethodSigs) : rawDdg;

    return new Artifact(metadata, calltree, enrichedDdg, Map.of());
  }
}
