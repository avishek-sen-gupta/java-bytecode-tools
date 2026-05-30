package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CallTreeNode(
    @JsonProperty("node_type") String nodeType,
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    int lineStart,
    int lineEnd,
    int sourceLineCount) {}
