package org.mojo.tools.bytecode.output;

import java.util.List;

public record DdgSlice(SliceSeed seed, List<SliceNode> nodes, List<SliceEdge> edges) {}
