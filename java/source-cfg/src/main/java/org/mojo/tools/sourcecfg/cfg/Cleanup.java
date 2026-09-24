package org.mojo.tools.sourcecfg.cfg;

import java.util.List;

/** A built copy of cleanup code (a finally block or resource closes): its entry and exits. */
record Cleanup(int entry, List<Pending> exits) {}
