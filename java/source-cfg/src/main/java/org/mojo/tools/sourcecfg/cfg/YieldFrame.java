package org.mojo.tools.sourcecfg.cfg;

/** A switch expression: where {@code yield} and arrow-expression arms deliver their value. */
record YieldFrame(int id) implements Frame {}
