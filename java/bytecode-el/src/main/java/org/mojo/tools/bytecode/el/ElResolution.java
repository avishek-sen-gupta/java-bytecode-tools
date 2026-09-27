package org.mojo.tools.bytecode.el;

import java.util.List;

public record ElResolution(
    ElKind kind,
    List<ChainStep> chain,
    Terminal terminal, // null only for CONDITIONAL and UNRESOLVED
    UnresolvedReason reason, // NONE unless kind == UNRESOLVED
    String detail // human-readable; names the class and member a code cannot
    ) {
  public static ElResolution unresolved(UnresolvedReason reason, String detail) {
    return new ElResolution(ElKind.UNRESOLVED, List.of(), null, reason, detail);
  }
}
