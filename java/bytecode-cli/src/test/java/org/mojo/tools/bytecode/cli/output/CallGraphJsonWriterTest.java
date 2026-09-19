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

    return new CallGraphBuilder.CallGraphResult(
        graph, callsites, methodLines, List.of(), List.of());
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

  /**
   * {@code seededFrom} is written by hand via {@code gen.writeArrayFieldStart("seededFrom")},
   * bypassing {@code BaseCommand.mapper}'s SNAKE_CASE naming strategy entirely (as do the other
   * top-level keys here, all hand-written rather than POJO-serialized). This camelCase key is the
   * exact string every reader (Java's {@code ForwardTracer}, Python's {@code calltree.seeded_from})
   * greps the JSON for; the empty-array case is exercised by {@link
   * #writesTopLevelFieldNamesMatchingSchema}, so this pins the non-empty case too.
   */
  @Test
  void writesSeededFromWhenPresent() throws IOException {
    Map<String, List<String>> graph = new LinkedHashMap<>();
    graph.put(CALLER, List.of(CALLEE));
    CallGraphBuilder.CallGraphResult result =
        new CallGraphBuilder.CallGraphResult(
            graph, new LinkedHashMap<>(), new LinkedHashMap<>(), List.of(CALLER), List.of());

    String json = streamedJson(result);
    ObjectMapper om = new ObjectMapper();
    Map<?, ?> parsed = om.readValue(json, Map.class);

    assertTrue(parsed.containsKey("seededFrom"), "must carry the camelCase key seededFrom");
    assertEquals(List.of(CALLER), parsed.get("seededFrom"));
  }

  private CallGraphBuilder.CallGraphResult resultWithCallSite(CallGraphBuilder.CallSiteRef ref) {
    Map<String, List<String>> graph = new LinkedHashMap<>();
    graph.put(CALLER, List.of(CALLEE));
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites = new LinkedHashMap<>();
    callsites.put(CALLER, Map.of(CALLEE, List.of(ref)));
    return new CallGraphBuilder.CallGraphResult(
        graph, callsites, new LinkedHashMap<>(), List.of(), List.of());
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> onlyCallSite(String json) throws IOException {
    Map<?, ?> parsed = new ObjectMapper().readValue(json, Map.class);
    Map<?, ?> byCaller = (Map<?, ?>) parsed.get("callsites");
    Map<?, ?> byCallee = (Map<?, ?>) byCaller.get(CALLER);
    return (Map<String, Object>) ((List<?>) byCallee.get(CALLEE)).get(0);
  }

  /**
   * An absent line and an absent stmtId are ABSENT KEYS, not the sentinels "" and 0.
   *
   * <p>buildcg used to write {@code "stmtId": ""} for an unreachable call site and {@code "line":
   * 0} for one with no source line, while cfg-root omitted those keys entirely — two conventions
   * for one fact in a single pipeline. An empty string that reads as a valid stmtId is the same
   * class of lie the (callee, line) identity was: "has no stmtId" and "is unreachable" are meant to
   * be the same fact, and a sentinel destroys that.
   */
  @Test
  void unreachableCallSiteOmitsStmtIdRatherThanWritingAnEmptyString() throws IOException {
    String json = streamedJson(resultWithCallSite(new CallGraphBuilder.CallSiteRef(null, 1066)));
    Map<String, Object> site = onlyCallSite(json);

    assertFalse(
        site.containsKey("stmtId"), "unreachable call site must OMIT stmtId, not emit \"\"");
    assertEquals(1066, site.get("line"), "an unreachable statement can still have a real line");
  }

  @Test
  void callSiteWithNoSourceLineOmitsLineRatherThanWritingZero() throws IOException {
    String stmtId = "<com.example.Svc: void process()>#s8";
    String json = streamedJson(resultWithCallSite(new CallGraphBuilder.CallSiteRef(stmtId, null)));
    Map<String, Object> site = onlyCallSite(json);

    assertFalse(site.containsKey("line"), "a line-less call site must OMIT line, not emit 0");
    assertEquals(stmtId, site.get("stmtId"), "it is in a block, so it still has an id");
  }

  @Test
  void ordinaryCallSiteCarriesBothKeys() throws IOException {
    String stmtId = "<com.example.Svc: void process()>#s0";
    String json = streamedJson(resultWithCallSite(new CallGraphBuilder.CallSiteRef(stmtId, 42)));
    Map<String, Object> site = onlyCallSite(json);

    assertEquals(Map.of("stmtId", stmtId, "line", 42), site);
  }

  @Test
  void writesSeededToAndOmitsSeededFromForABackwardSlice() throws IOException {
    var result =
        new CallGraphBuilder.CallGraphResult(
            Map.of("<A: void a()>", List.of("<B: void b()>")),
            Map.of(),
            Map.of(),
            List.of(),
            List.of("<B: void b()>"));

    String json = streamedJson(result);

    assertTrue(json.contains("\"seededTo\""), "a backward slice announces itself: " + json);
    assertFalse(
        json.contains("\"seededFrom\""), "seededFrom and seededTo are mutually exclusive: " + json);
  }

  @Test
  void refusesToWriteBothSeedingMarkers() {
    var contradictory =
        new CallGraphBuilder.CallGraphResult(
            Map.of(), Map.of(), Map.of(), List.of("<A: void a()>"), List.of("<B: void b()>"));

    assertThrows(
        IllegalArgumentException.class,
        () -> streamedJson(contradictory),
        "a graph that claims to be both forward- and backward-seeded would make every consumer "
            + "guard ambiguous");
  }
}
