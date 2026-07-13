package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

@JsonInclude(JsonInclude.Include.NON_NULL)
@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CfgChild(
    @JsonProperty("class") String className,
    String method,
    String methodSignature,
    Integer callSiteLine,
    String callSiteStmtId,
    Boolean ref,
    Boolean cycle,
    Boolean filtered) {}
