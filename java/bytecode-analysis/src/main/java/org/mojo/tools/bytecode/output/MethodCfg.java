package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;
import java.util.Map;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record MethodCfg(
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    int lineStart,
    int lineEnd,
    int sourceLineCount,
    List<SourceLine> sourceTrace,
    List<Map<String, Object>> blocks,
    List<Map<String, Object>> edges,
    List<TrapHandler> traps,
    List<CfgChild> children) {}
