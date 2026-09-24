package org.mojo.tools.sourcecfg.cfg;

/** {@code label} is empty for an unlabelled loop. */
record LoopFrame(int id, String label, int continueTarget) implements Frame {}
