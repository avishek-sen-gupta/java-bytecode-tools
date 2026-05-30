package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;

public record SliceEdge(
    SliceEndpoint from, SliceEndpoint to, @JsonProperty("edge_info") SliceEdgeInfo edgeInfo) {}
