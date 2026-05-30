package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;

public record SliceSeed(String method, @JsonProperty("local_var") String localVar) {}
