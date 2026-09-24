package org.mojo.tools.sourcecfg.graph;

public record GraphEdge(String from, String to, EdgeKind kind, String label) {}
