package org.mojo.tools.sourcecfg.cfg;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import org.mojo.tools.sourcecfg.Declaration;
import org.mojo.tools.sourcecfg.ResolvedCall;
import org.mojo.tools.sourcecfg.SourceSpan;

/**
 * The mutable accumulator for one method's build. It never escapes {@link MethodBuild}; {@link
 * #finish} hands out immutable copies.
 */
final class Assembly {
  private final List<CfgNode> nodes = new ArrayList<>();
  private final Set<FlowEdge> edges = new LinkedHashSet<>();
  private final Map<Integer, List<Pending>> collected = new HashMap<>();
  private final Map<String, Cleanup> cleanups = new HashMap<>();
  private final Set<String> routed = new HashSet<>();
  private int frames = 0;
  private int sentinels = 0;

  int add(
      NodeKind kind,
      SourceSpan span,
      String text,
      List<ResolvedCall> calls,
      List<String> raises,
      boolean synthetic,
      Continuation continuation) {
    int id = nodes.size();
    nodes.add(new CfgNode(id, kind, span, text, calls, raises, synthetic, continuation));
    return id;
  }

  List<Pending> link(List<Pending> from, int to) {
    from.forEach(p -> edges.add(new FlowEdge(p.from(), to, p.label())));
    return List.of(new Pending(to, EdgeLabel.SEQUENTIAL));
  }

  int newFrameId() {
    return frames++;
  }

  /** A placeholder node id, never a real node: see {@link #rewire}. */
  int newSentinel() {
    return -(++sentinels);
  }

  void collect(int frameId, List<Pending> pending) {
    collected.computeIfAbsent(frameId, k -> new ArrayList<>()).addAll(pending);
  }

  List<Pending> collected(int frameId) {
    return List.copyOf(collected.getOrDefault(frameId, List.of()));
  }

  Optional<Cleanup> cleanup(String key) {
    return Optional.ofNullable(cleanups.get(key));
  }

  Cleanup remember(String key, Cleanup cleanup) {
    cleanups.put(key, cleanup);
    return cleanup;
  }

  boolean firstRoute(String key) {
    return routed.add(key);
  }

  /**
   * Replaces the edges out of {@code sentinel} with edges from {@code from}; returns their targets.
   */
  List<Integer> rewire(int sentinel, List<Pending> from) {
    List<FlowEdge> outOfSentinel = edges.stream().filter(e -> e.from() == sentinel).toList();
    edges.removeAll(outOfSentinel);
    outOfSentinel.forEach(e -> link(from, e.to()));
    return outOfSentinel.stream().map(FlowEdge::to).distinct().toList();
  }

  MethodCfg finish(Declaration declaration) {
    return new MethodCfg(declaration, List.copyOf(nodes), List.copyOf(edges));
  }
}
