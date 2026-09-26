package org.mojo.tools.bytecode.el;

import java.util.List;

public record ElResolution(
    ElKind kind,
    List<ChainStep> chain,
    ELMethodResolver.ResolvedMethod terminal,
    String reason // non-null only when kind == UNRESOLVED
    ) {
  public static ElResolution unresolved(String reason) {
    return new ElResolution(ElKind.UNRESOLVED, List.of(), null, reason);
  }
}
