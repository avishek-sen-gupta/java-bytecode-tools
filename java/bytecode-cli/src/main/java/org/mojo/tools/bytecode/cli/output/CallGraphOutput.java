package org.mojo.tools.bytecode.cli.output;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;
import java.util.Map;
import org.mojo.tools.bytecode.CallGraphBuilder;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record CallGraphOutput(
    Map<String, List<String>> callees,
    Map<String, Map<String, Integer>> callsites,
    Map<String, CallGraphBuilder.MethodLineRange> methodLines) {}
