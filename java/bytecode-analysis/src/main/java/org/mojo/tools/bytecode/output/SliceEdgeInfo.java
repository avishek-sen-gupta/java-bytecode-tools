package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record SliceEdgeInfo(String kind, String field) {}
