package org.mojo.tools.sourcecfg.cfg;

import java.util.List;

/** The resources opened so far in a try-with-resources, closed in reverse on any exit. */
record ResourceFrame(int id, List<Closer> closers, List<Frame> outer) implements Frame {}
