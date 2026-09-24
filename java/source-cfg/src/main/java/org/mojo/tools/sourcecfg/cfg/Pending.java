package org.mojo.tools.sourcecfg.cfg;

/** A dangling edge out of node {@code from}, waiting for its target. */
record Pending(int from, EdgeLabel label) {}
