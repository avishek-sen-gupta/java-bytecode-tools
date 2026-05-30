package org.mojo.tools.bytecode.output;

import java.util.List;
import java.util.Map;

public record CallTree(
    Map<String, CallTreeNode> nodes, List<CallTreeEdge> calls, Map<String, Object> metadata) {}
