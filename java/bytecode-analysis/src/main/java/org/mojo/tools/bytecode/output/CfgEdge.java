package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record CfgEdge(
    @JsonProperty("fromBlock") String fromBlock,
    @JsonProperty("toBlock") String toBlock,
    @JsonProperty("label") String label,
    @JsonProperty("kind") String kind,
    @JsonProperty("trapType") String trapType) {}
