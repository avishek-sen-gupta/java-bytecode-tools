package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import org.mojo.tools.sourcecfg.Declaration;

/** One method's source-shaped CFG. Node 0 is ENTRY and node 1 is EXIT. */
public record MethodCfg(Declaration declaration, List<CfgNode> nodes, List<FlowEdge> edges) {}
