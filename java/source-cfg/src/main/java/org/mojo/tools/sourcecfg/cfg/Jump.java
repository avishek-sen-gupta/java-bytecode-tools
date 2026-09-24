package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import java.util.function.Consumer;
import java.util.function.Predicate;

/**
 * An abrupt transfer: {@code key} identifies its destination (so cleanup copies can be shared by
 * every jump to it), {@code arrive} wires the pending edges once they reach it.
 */
record Jump(
    Continuation kind, String key, Predicate<Frame> isTarget, Consumer<List<Pending>> arrive) {}
