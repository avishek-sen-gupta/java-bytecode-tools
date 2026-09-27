package org.mojo.tools.bytecode.el;

import java.util.List;

public record ElResolution(
    ElKind kind,
    List<ChainStep> chain,
    Terminal terminal, // null only for CONDITIONAL and UNRESOLVED
    String reason // empty unless kind == UNRESOLVED
    ) {
  public static ElResolution unresolved(String reason) {
    return new ElResolution(ElKind.UNRESOLVED, List.of(), null, reason);
  }
}
