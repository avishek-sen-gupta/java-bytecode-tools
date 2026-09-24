package org.mojo.tools.sourcecfg.cfg;

/**
 * A labelled statement, or a switch statement ({@code unlabelledTarget}: the target of a bare
 * {@code break}).
 */
record BreakFrame(int id, String label, boolean unlabelledTarget) implements Frame {}
