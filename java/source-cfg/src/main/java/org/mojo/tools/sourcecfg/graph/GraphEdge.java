package org.mojo.tools.sourcecfg.graph;

import org.mojo.tools.sourcecfg.cfg.EdgeLabel;

public record GraphEdge(String from, String to, EdgeKind kind, EdgeLabel label) {}
