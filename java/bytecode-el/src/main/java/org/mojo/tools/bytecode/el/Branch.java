package org.mojo.tools.bytecode.el;

import java.util.List;

/**
 * One arm of a ternary, classified in its own right so no consumer has to re-derive it. A branch
 * that could not be walked carries {@link ElKind#UNRESOLVED}, a reason, and no terminal.
 */
public record Branch(
    ElKind kind,
    List<ChainStep> chain,
    Terminal terminal,
    UnresolvedReason reason,
    String detail) {}
