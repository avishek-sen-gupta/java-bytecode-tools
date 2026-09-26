package org.mojo.tools.bytecode.el;

import java.util.List;

public sealed interface ChainStep permits PropertyStep, IndexStep, ConditionalStep {}

record PropertyStep(
    String property, String declaringClass, String getter, String returnType, String elementType)
    implements ChainStep {}

record IndexStep(String resolvedType) implements ChainStep {}

record ConditionalStep(List<ChainStep> trueBranch, List<ChainStep> falseBranch)
    implements ChainStep {}
