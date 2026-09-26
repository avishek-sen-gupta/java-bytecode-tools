package org.mojo.tools.bytecode.el;

public sealed interface ChainStep permits PropertyStep, IndexStep, ConditionalStep {}
