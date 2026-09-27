package org.mojo.tools.bytecode.el;

/**
 * The Java method an EL expression ultimately binds to, named rather than reflected: the declaring
 * class and method name are what a Soot signature is matched on downstream.
 */
public record Terminal(String declaringClass, String methodName) {}
