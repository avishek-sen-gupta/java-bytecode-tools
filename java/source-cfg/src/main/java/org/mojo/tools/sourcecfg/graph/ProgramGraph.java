package org.mojo.tools.sourcecfg.graph;

import java.util.List;

public record ProgramGraph(String root, List<GraphNode> nodes, List<GraphEdge> edges) {}
