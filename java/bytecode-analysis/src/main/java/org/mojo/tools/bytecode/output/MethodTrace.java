package org.mojo.tools.bytecode.output;

import java.util.List;

public record MethodTrace(String method, String methodSignature, List<TracePath> paths) {}
