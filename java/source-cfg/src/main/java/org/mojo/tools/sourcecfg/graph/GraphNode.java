package org.mojo.tools.sourcecfg.graph;

import org.mojo.tools.sourcecfg.cfg.CfgNode;

public record GraphNode(String id, String method, CfgNode cfg, boolean approximateSignature) {}
