package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record UsageEntry(
    @JsonProperty("class") String className,
    String method,
    @JsonProperty("method_signature") String methodSig,
    int line,
    String kind) {}
