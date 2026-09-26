package org.mojo.tools.bytecode.el;

public record PropertyStep(
    String property, String declaringClass, String getter, String returnType, String elementType)
    implements ChainStep {}
