package org.mojo.tools.bytecode.el;

import java.util.List;

/**
 * The result of walking one AstValue chain: the steps resolved, and why the walk stopped short.
 *
 * <p>Failing carries no steps at all rather than a truncated prefix, so a caller cannot mistake a
 * partial chain for a whole one.
 */
public record ChainWalk(List<ChainStep> steps, UnresolvedReason reason, String detail) {

  public static ChainWalk ok(List<ChainStep> steps) {
    return new ChainWalk(steps, UnresolvedReason.NONE, "");
  }

  public static ChainWalk failed(UnresolvedReason reason, String detail) {
    return new ChainWalk(List.of(), reason, detail);
  }

  public boolean succeeded() {
    return reason == UnresolvedReason.NONE;
  }
}
