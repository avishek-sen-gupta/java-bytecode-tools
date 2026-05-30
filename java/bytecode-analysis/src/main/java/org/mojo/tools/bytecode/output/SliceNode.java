package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;

public record SliceNode(
    String method,
    String stmtId,
    String stmt,
    @JsonProperty("local_var") String localVar,
    int line,
    String kind) {}
