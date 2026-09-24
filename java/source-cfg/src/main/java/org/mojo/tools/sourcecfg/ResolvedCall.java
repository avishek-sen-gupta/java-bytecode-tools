package org.mojo.tools.sourcecfg;

import java.util.List;
import javax.lang.model.type.TypeMirror;

/**
 * One call: the method javac bound it to, and the concrete methods that may run. For UNRESOLVED
 * calls (only with --allow-errors) the static target's value is the call's source text.
 */
public record ResolvedCall(
    CallKind kind,
    MethodSignature staticTarget,
    List<MethodSignature> targets,
    List<TypeMirror> thrownTypes,
    boolean deferredArgument) {}
