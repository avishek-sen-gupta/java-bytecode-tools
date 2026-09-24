package org.mojo.tools.sourcecfg.graph;

import java.util.EnumSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.IntStream;
import java.util.stream.Stream;
import org.mojo.tools.sourcecfg.CallKind;
import org.mojo.tools.sourcecfg.Declaration;
import org.mojo.tools.sourcecfg.DeclarationIndex;
import org.mojo.tools.sourcecfg.MethodSignature;
import org.mojo.tools.sourcecfg.SourceSpan;
import org.mojo.tools.sourcecfg.cfg.CfgNode;
import org.mojo.tools.sourcecfg.cfg.Continuation;
import org.mojo.tools.sourcecfg.cfg.EdgeLabel;
import org.mojo.tools.sourcecfg.cfg.MethodCfg;
import org.mojo.tools.sourcecfg.cfg.MethodCfgBuilder;
import org.mojo.tools.sourcecfg.cfg.NodeKind;

/**
 * Stitches method CFGs reachable from a root into one graph. Callees are shared, not inlined per
 * call site, so call/return edges are not matched per site: a path walk must pair each return with
 * the call it came through.
 */
public final class ProgramGraphBuilder {
  private static final Set<CallKind> LINKED =
      EnumSet.of(CallKind.INVOKE, CallKind.NEW, CallKind.IMPLICIT);
  private static final int ENTRY = 0;
  private static final int EXIT = 1;

  private final DeclarationIndex index;
  private final MethodCfgBuilder builder;

  public ProgramGraphBuilder(DeclarationIndex index, MethodCfgBuilder builder) {
    this.index = index;
    this.builder = builder;
  }

  public ProgramGraph build(Declaration root) {
    List<MethodCfg> methods = reachable(List.of(root), Set.of(root.signature().value()), List.of());
    Map<String, Integer> position =
        IntStream.range(0, methods.size())
            .boxed()
            .collect(Collectors.toMap(i -> signatureOf(methods.get(i)), Function.identity()));
    List<String> opaque =
        methods.stream()
            .flatMap(this::linkedTargets)
            .filter(t -> !position.containsKey(t))
            .distinct()
            .toList();
    Map<String, String> ids =
        Stream.concat(
                position.entrySet().stream()
                    .map(e -> Map.entry(e.getKey(), methodNode(e.getValue(), ENTRY))),
                IntStream.range(0, opaque.size()).mapToObj(i -> Map.entry(opaque.get(i), "o" + i)))
            .collect(Collectors.toMap(Map.Entry::getKey, Map.Entry::getValue));
    List<GraphNode> nodes =
        Stream.concat(
                IntStream.range(0, methods.size())
                    .boxed()
                    .flatMap(i -> methodNodes(i, methods.get(i))),
                IntStream.range(0, opaque.size()).mapToObj(i -> opaqueNode(i, opaque.get(i))))
            .toList();
    List<GraphEdge> edges =
        Stream.concat(
                IntStream.range(0, methods.size())
                    .boxed()
                    .flatMap(i -> flowEdges(i, methods.get(i))),
                IntStream.range(0, methods.size())
                    .boxed()
                    .flatMap(i -> callEdges(i, methods.get(i), ids, position)))
            .distinct()
            .toList();
    return new ProgramGraph(root.signature().value(), nodes, edges);
  }

  private List<MethodCfg> reachable(
      List<Declaration> layer, Set<String> seen, List<MethodCfg> built) {
    if (layer.isEmpty()) {
      return built;
    }
    List<MethodCfg> cfgs = layer.stream().map(builder::build).toList();
    List<String> next =
        cfgs.stream()
            .flatMap(cfg -> linkedTargets(cfg).distinct().sorted())
            .filter(target -> !seen.contains(target))
            .distinct()
            .toList();
    Set<String> nowSeen =
        Stream.concat(seen.stream(), next.stream()).collect(Collectors.toUnmodifiableSet());
    List<Declaration> nextLayer =
        next.stream()
            .flatMap(t -> Optional.ofNullable(index.bySignature().get(t)).stream())
            .toList();
    return reachable(nextLayer, nowSeen, Stream.concat(built.stream(), cfgs.stream()).toList());
  }

  private Stream<String> linkedTargets(MethodCfg cfg) {
    return cfg.nodes().stream()
        .flatMap(n -> n.calls().stream())
        .filter(c -> LINKED.contains(c.kind()))
        .flatMap(c -> c.targets().stream())
        .map(MethodSignature::value);
  }

  private Stream<GraphNode> methodNodes(int method, MethodCfg cfg) {
    return cfg.nodes().stream()
        .map(
            n ->
                new GraphNode(
                    methodNode(method, n.id()),
                    signatureOf(cfg),
                    n,
                    cfg.declaration().signature().approximate()));
  }

  private GraphNode opaqueNode(int index, String signature) {
    CfgNode placeholder =
        new CfgNode(
            0,
            NodeKind.OPAQUE,
            SourceSpan.NONE,
            signature,
            List.of(),
            List.of(),
            false,
            Continuation.NONE);
    return new GraphNode("o" + index, signature, placeholder, false);
  }

  private Stream<GraphEdge> flowEdges(int method, MethodCfg cfg) {
    return cfg.edges().stream()
        .map(
            e ->
                new GraphEdge(
                    methodNode(method, e.from()),
                    methodNode(method, e.to()),
                    EdgeKind.FLOW,
                    e.label()));
  }

  private Stream<GraphEdge> callEdges(
      int method, MethodCfg cfg, Map<String, String> ids, Map<String, Integer> position) {
    return cfg.nodes().stream()
        .flatMap(
            n ->
                n.calls().stream()
                    .filter(c -> LINKED.contains(c.kind()))
                    .flatMap(c -> c.targets().stream())
                    .map(MethodSignature::value)
                    .flatMap(
                        target ->
                            callAndReturn(methodNode(method, n.id()), target, ids, position)));
  }

  private Stream<GraphEdge> callAndReturn(
      String site, String target, Map<String, String> ids, Map<String, Integer> position) {
    GraphEdge call = new GraphEdge(site, ids.get(target), EdgeKind.CALL, EdgeLabel.CALL);
    return Optional.ofNullable(position.get(target))
        .map(
            callee ->
                Stream.of(
                    call,
                    new GraphEdge(
                        methodNode(callee, EXIT), site, EdgeKind.RETURN, EdgeLabel.RETURN)))
        .orElse(Stream.of(call));
  }

  private String methodNode(int method, int node) {
    return "m" + method + ":n" + node;
  }

  private String signatureOf(MethodCfg cfg) {
    return cfg.declaration().signature().value();
  }
}
