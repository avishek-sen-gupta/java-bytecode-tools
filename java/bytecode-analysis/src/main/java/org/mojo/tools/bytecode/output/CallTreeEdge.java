package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.Map;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CallTreeEdge(
    @JsonProperty("from") String fromSig,
    String to,
    int callSiteLine,
    @JsonProperty("edge_info") Map<String, Object> edgeInfo,
    Boolean cycle) {}
