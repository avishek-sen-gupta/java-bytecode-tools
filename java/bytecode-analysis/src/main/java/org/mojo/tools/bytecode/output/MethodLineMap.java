package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.Map;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record MethodLineMap(
    String method,
    String signature,
    int lineStart,
    int lineEnd,
    int stmtCount,
    int sourceLines,
    Map<Integer, Integer> lineMap) {}
