package org.mojo.tools.sourcecfg;

/**
 * A method signature in SootUp format. {@code approximate} marks anonymous and local class
 * constructors, whose captured-variable parameters javac chooses internally.
 */
public record MethodSignature(String value, boolean approximate) {}
