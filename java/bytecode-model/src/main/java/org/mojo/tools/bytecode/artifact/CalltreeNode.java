package org.mojo.tools.bytecode.artifact;

import java.util.List;

public record CalltreeNode(
    String id,
    String className,
    String methodName,
    TypeTree returnType,
    List<TypeTree> paramTypes) {}
