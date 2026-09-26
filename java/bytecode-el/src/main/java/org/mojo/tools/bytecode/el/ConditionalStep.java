package org.mojo.tools.bytecode.el;

import java.util.List;

public record ConditionalStep(List<ChainStep> trueBranch, List<ChainStep> falseBranch)
    implements ChainStep {}
