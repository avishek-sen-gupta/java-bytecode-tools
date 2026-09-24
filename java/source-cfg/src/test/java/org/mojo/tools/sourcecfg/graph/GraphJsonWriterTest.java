package org.mojo.tools.sourcecfg.graph;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import java.util.stream.StreamSupport;
import org.junit.jupiter.api.Test;

class GraphJsonWriterTest {
  private final ObjectMapper mapper = new ObjectMapper();

  private JsonNode byId(JsonNode json, String id) {
    return StreamSupport.stream(json.get("nodes").spliterator(), false)
        .filter(n -> n.get("id").asText().equals(id))
        .findFirst()
        .orElseThrow();
  }

  private List<String> fieldNames(JsonNode node) {
    return StreamSupport.stream(((Iterable<String>) node::fieldNames).spliterator(), false)
        .toList();
  }

  @Test
  void writesTheCrossLanguageSchema() throws Exception {
    ProgramGraph graph = new ProgramFixture("program").graph("demo.App#total");
    JsonNode json = mapper.readTree(new GraphJsonWriter(mapper).toJson(graph));

    assertEquals("<demo.App: double total(demo.Shape)>", json.get("root").asText());

    JsonNode entry = byId(json, "m0:n0");
    assertEquals("entry", entry.get("kind").asText());
    assertEquals("App.java", entry.get("fileName").asText());
    assertEquals(7, entry.get("startLine").asInt());
    assertEquals("double total(Shape s)", entry.get("text").asText());
    assertEquals(false, entry.get("approximateSignature").asBoolean());

    JsonNode call = byId(json, "m0:n2");
    assertEquals(
        List.of(
            "id",
            "kind",
            "method",
            "sourcePath",
            "fileName",
            "startLine",
            "endLine",
            "text",
            "source",
            "calls",
            "raises"),
        fieldNames(call));
    assertEquals("return", call.get("kind").asText());
    assertEquals(
        List.of(8, 8), List.of(call.get("startLine").asInt(), call.get("endLine").asInt()));
    assertEquals("return s.area() + Math.abs(-1);", call.get("source").asText());
    assertEquals("invoke", call.get("calls").get(0).get("kind").asText());
    assertEquals("<demo.Shape: double area()>", call.get("calls").get(0).get("static").asText());
    assertEquals(2, call.get("calls").get(0).get("targets").size());
    assertEquals(false, call.get("calls").get(0).get("deferredArg").asBoolean());
    assertEquals("<java.lang.Math: int abs(int)>", call.get("calls").get(1).get("static").asText());
    assertEquals("java.lang.RuntimeException", call.get("raises").get(0).asText());

    JsonNode opaque = byId(json, "o0");
    assertEquals(List.of("id", "kind", "method"), fieldNames(opaque));
    assertEquals("opaque", opaque.get("kind").asText());

    JsonNode callEdge =
        StreamSupport.stream(json.get("edges").spliterator(), false)
            .filter(e -> e.get("to").asText().equals("o0"))
            .findFirst()
            .orElseThrow();
    assertEquals(
        List.of("m0:n2", "call", ""),
        List.of(
            callEdge.get("from").asText(),
            callEdge.get("kind").asText(),
            callEdge.get("label").asText()));
  }
}
