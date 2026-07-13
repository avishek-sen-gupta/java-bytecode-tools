package org.mojo.tools.bytecode.cli.output;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.CallGraphBuilder;

class CallGraphJsonWriterTest {

  private static final String CALLER = "<com.example.Svc: void process()>";
  private static final String CALLEE =
      "<com.example.Dao: java.lang.String lookup(java.lang.String)>";

  /** Pins the schema CallGraphJsonWriter must match — mirrors the pre-streaming output shape. */
  @JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
  private record LegacyCallGraphOutput(
      Map<String, List<String>> callees,
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites,
      Map<String, CallGraphBuilder.MethodLineRange> methodLines) {}

  private CallGraphBuilder.CallGraphResult sampleResult() {
    Map<String, List<String>> graph = new LinkedHashMap<>();
    graph.put(CALLER, List.of(CALLEE));

    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites = new LinkedHashMap<>();
    callsites.put(
        CALLER,
        Map.of(CALLEE, List.of(new CallGraphBuilder.CallSiteRef("<Svc: void process()>#s0", 42))));

    Map<String, CallGraphBuilder.MethodLineRange> methodLines = new LinkedHashMap<>();
    methodLines.put(CALLER, new CallGraphBuilder.MethodLineRange(10, 20));

    return new CallGraphBuilder.CallGraphResult(graph, callsites, methodLines);
  }

  // Mirrors BaseCommand.mapper's configuration exactly, since BuildCgCommand streams through
  // that same mapper in production.
  private static ObjectMapper productionMapper() {
    return new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
        .enable(SerializationFeature.INDENT_OUTPUT);
  }

  private String streamedJson(CallGraphBuilder.CallGraphResult result) throws IOException {
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    ObjectMapper om = productionMapper();
    try (JsonGenerator gen = om.createGenerator(out, JsonEncoding.UTF8)) {
      new CallGraphJsonWriter().write(gen, result);
    }
    return out.toString();
  }

  private String legacyJson(CallGraphBuilder.CallGraphResult result) throws IOException {
    LegacyCallGraphOutput legacy =
        new LegacyCallGraphOutput(result.graph(), result.callsites(), result.methodLines());
    return productionMapper().writeValueAsString(legacy);
  }

  @Test
  void producesSameJsonAsLegacyObjectMapperWrite() throws IOException {
    CallGraphBuilder.CallGraphResult result = sampleResult();

    ObjectMapper reparse = new ObjectMapper();
    Object streamed = reparse.readValue(streamedJson(result), Object.class);
    Object legacy = reparse.readValue(legacyJson(result), Object.class);

    assertEquals(legacy, streamed);
  }

  @Test
  void writesTopLevelFieldNamesMatchingSchema() throws IOException {
    String json = streamedJson(sampleResult());
    ObjectMapper om = new ObjectMapper();
    Map<?, ?> parsed = om.readValue(json, Map.class);

    assertEquals(java.util.Set.of("callees", "callsites", "methodLines"), parsed.keySet());
  }
}
