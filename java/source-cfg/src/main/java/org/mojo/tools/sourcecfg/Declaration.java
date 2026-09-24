package org.mojo.tools.sourcecfg;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.TreePath;
import java.util.List;

/**
 * One body to build a CFG for. {@code path} is the method's tree, or the class's tree for a class
 * initializer; {@code prelude} holds the initializer members javac runs before the body.
 */
public record Declaration(
    MethodSignature signature,
    DeclarationKind kind,
    String owner,
    String name,
    CompilationUnitTree unit,
    TreePath path,
    List<TreePath> prelude) {}
