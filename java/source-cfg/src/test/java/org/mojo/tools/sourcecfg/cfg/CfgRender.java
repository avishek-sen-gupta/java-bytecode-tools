package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

/** Human-readable edge sets, so CFG tests read like the source they describe. */
final class CfgRender {
  Set<String> edges(MethodCfg cfg) {
    Map<Integer, String> names = names(cfg);
    return cfg.edges().stream()
        .map(e -> names.get(e.from()) + arrow(e.label()) + names.get(e.to()))
        .collect(Collectors.toUnmodifiableSet());
  }

  Map<Integer, String> names(MethodCfg cfg) {
    List<String> base = cfg.nodes().stream().map(this::baseName).toList();
    return IntStream.range(0, base.size())
        .boxed()
        .collect(Collectors.toMap(i -> cfg.nodes().get(i).id(), i -> withOccurrence(base, i)));
  }

  private String withOccurrence(List<String> base, int index) {
    long occurrence = base.subList(0, index + 1).stream().filter(base.get(index)::equals).count();
    return occurrence == 1 ? base.get(index) : base.get(index) + "#" + occurrence;
  }

  private String baseName(CfgNode node) {
    return switch (node.kind()) {
      case ENTRY -> "ENTRY";
      case EXIT -> "EXIT";
      case FINALLY -> "finally[" + node.continuation().name().toLowerCase(Locale.ROOT) + "]";
      default -> node.text();
    };
  }

  private String arrow(String label) {
    return label.isEmpty() ? " -> " : " -" + label + "-> ";
  }
}
