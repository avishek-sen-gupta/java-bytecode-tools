package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record LineMapOutput(
    @JsonProperty("class") String className, int methodCount, List<MethodLineMap> methods) {}
