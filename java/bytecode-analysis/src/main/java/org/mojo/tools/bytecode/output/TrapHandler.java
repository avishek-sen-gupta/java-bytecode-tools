package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record TrapHandler(
    String handler, String type, List<String> coveredBlocks, List<String> handlerBlocks) {}
