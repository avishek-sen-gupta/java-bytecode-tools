package org.mojo.tools.bytecode.artifact;

import java.util.List;
import java.util.Map;

/**
 * @param definedLocal the local this statement assigns, or "" when it assigns none
 * @param baseOnlyLocals locals this statement uses ONLY as a base or receiver -- the object acted
 *     upon, never a value flowing in. A local appearing anywhere as a value is excluded, so {@code
 *     $x = virtualinvoke $a.foo($a)} lists nothing. Both are computed from the Jimple AST by the
 *     producer, because consumers of the serialised artifact have no AST to derive them from.
 */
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
    Map<String, Object> returnOp,
    String definedLocal,
    List<String> baseOnlyLocals) {}
