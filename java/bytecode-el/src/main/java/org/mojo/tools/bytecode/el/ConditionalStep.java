package org.mojo.tools.bytecode.el;

public record ConditionalStep(Branch trueBranch, Branch falseBranch) implements ChainStep {}
