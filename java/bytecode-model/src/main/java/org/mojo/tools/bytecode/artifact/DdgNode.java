package org.mojo.tools.bytecode.artifact;

import java.util.Map;

public record DdgNode(
    String id,
    String method,
    String stmtId,
    String stmt,
    int line,
    StmtKind kind,
    Map<String, String> call,
    Map<String, Object> leftOp,
    Map<String, Object> rightOp,
    Map<String, Object> invokeExpr,
    Map<String, Object> returnOp) {}
