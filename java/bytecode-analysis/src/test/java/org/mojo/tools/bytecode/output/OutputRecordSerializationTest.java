package org.mojo.tools.bytecode.output;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class OutputRecordSerializationTest {

  // Replicates BaseCommand.mapper exactly
  private final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  @Test
  void callTreeNode_preserves_camel_case_json_keys() throws Exception {
    var node =
        new CallTreeNode(
            "java_method", "com.example.Foo", "bar", "<com.example.Foo: void bar()>", 10, 20, 11);
    String json = mapper.writeValueAsString(node);
    assertTrue(json.contains("\"node_type\""), "must have node_type key");
    assertTrue(json.contains("\"class\""), "must have class key");
    assertTrue(json.contains("\"method\""), "must have method key");
    assertTrue(json.contains("\"methodSignature\""), "must preserve camelCase");
    assertTrue(json.contains("\"lineStart\""), "must preserve camelCase");
    assertFalse(json.contains("\"class_name\""), "must not snake-case className field");
  }

  @Test
  void callTreeEdge_from_key_and_edge_info_key() throws Exception {
    var edge = new CallTreeEdge("<Foo: void a()>", "<Bar: void b()>", 42, Map.of(), null);
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"from\""), "must serialize as 'from'");
    assertTrue(json.contains("\"to\""), "must serialize as 'to'");
    assertTrue(json.contains("\"edge_info\""), "must serialize as 'edge_info'");
    assertFalse(json.contains("\"cycle\""), "null cycle must be absent");
  }

  @Test
  void callTreeEdge_cycle_present_when_true() throws Exception {
    var edge = new CallTreeEdge("<Foo: void a()>", "<Bar: void b()>", 42, Map.of(), Boolean.TRUE);
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"cycle\""));
  }

  @Test
  void cfgEdge_label_kind_trapType_absent_when_null() throws Exception {
    var edge = new CfgEdge("B0", "B1", null, null, null);
    String json = mapper.writeValueAsString(edge);
    assertFalse(json.contains("\"label\""), "null label must be absent");
    assertFalse(json.contains("\"kind\""), "null kind must be absent");
    assertFalse(json.contains("\"trapType\""), "null trapType must be absent");
    assertTrue(json.contains("\"fromBlock\""), "must preserve fromBlock");
    assertTrue(json.contains("\"toBlock\""), "must preserve toBlock");
  }

  @Test
  void cfgEdge_trap_edge_has_separate_kind_and_trapType() throws Exception {
    var edge = new CfgEdge("B0", "B3", null, "trap", "java.lang.IOException");
    String json = mapper.writeValueAsString(edge);
    assertTrue(json.contains("\"kind\" : \"trap\""));
    assertTrue(json.contains("\"trapType\" : \"java.lang.IOException\""));
  }

  @Test
  void usageEntry_method_signature_key() throws Exception {
    var entry = new UsageEntry("com.Foo", "bar", "<com.Foo: void bar()>", 10, "invoke");
    String json = mapper.writeValueAsString(entry);
    assertTrue(json.contains("\"class\""), "must have class key");
    assertTrue(json.contains("\"method_signature\""), "must have method_signature key");
    assertFalse(json.contains("\"method_sig\""), "must not use wrong key");
  }

  @Test
  void trapHandler_has_covered_blocks_and_handler_blocks() throws Exception {
    var trap =
        new TrapHandler("B3", "java.lang.Exception", List.of("B0", "B1"), List.of("B3", "B4"));
    String json = mapper.writeValueAsString(trap);
    assertTrue(json.contains("\"handler\""));
    assertTrue(json.contains("\"type\""));
    assertTrue(json.contains("\"coveredBlocks\""));
    assertTrue(json.contains("\"handlerBlocks\""));
  }
}
