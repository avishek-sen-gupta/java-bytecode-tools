package org.mojo.tools.bytecode.cli.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record ResolvedCall(
    @JsonProperty("declaring_type") String declaringType,
    String signature,
    @JsonProperty("return_type") String returnType) {}
