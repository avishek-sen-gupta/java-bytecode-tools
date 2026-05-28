package tools.bytecode.cfg;

import static org.junit.jupiter.api.Assertions.*;

import fr.inria.controlflow.ControlFlowBuilder;
import fr.inria.controlflow.ControlFlowGraph;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import spoon.Launcher;
import spoon.reflect.declaration.CtMethod;
import spoon.support.compiler.VirtualFile;

class SourceCfgAdapterTest {

  private static final String FIXTURE =
      """
      package com.example;
      public class Greeter {
          public String greet(boolean flag) {
              if (flag) {
                  return "hello";
              } else {
                  return "bye";
              }
          }
      }
      """;

  private CtMethod<?> parseMethod() {
    Launcher launcher = new Launcher();
    launcher.addInputResource(new VirtualFile(FIXTURE, "com/example/Greeter.java"));
    launcher.getEnvironment().setNoClasspath(true);
    launcher.getEnvironment().setComplianceLevel(21);
    launcher.buildModel();
    return launcher
        .getFactory()
        .Class()
        .get("com.example.Greeter")
        .getMethodsByName("greet")
        .get(0);
  }

  @Test
  void adapt_returns_trace_and_ref_index_keys() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    Map<String, Object> result = SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet");
    assertTrue(result.containsKey("trace"));
    assertTrue(result.containsKey("refIndex"));
  }

  @Test
  void trace_has_required_fields() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>)
            SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    assertEquals("com.example.Greeter", trace.get("class"));
    assertEquals("greet", trace.get("method"));
    assertEquals("com.example.Greeter.greet()", trace.get("methodSignature"));
    assertTrue(trace.containsKey("blocks"));
    assertTrue(trace.containsKey("edges"));
    assertEquals(List.of(), trace.get("traps"));
    assertEquals(List.of(), trace.get("children"));
  }

  @Test
  void blocks_are_non_empty_and_have_ids_and_stmts() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>)
            SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> blocks = (List<Map<String, Object>>) trace.get("blocks");
    assertFalse(blocks.isEmpty());
    // Simple if/else fixture always produces exactly 3 real blocks: condition + two return branches
    assertEquals(3, blocks.size());
    Map<String, Object> first = blocks.get(0);
    assertEquals("B0", first.get("id"));
    assertFalse(((List<?>) first.get("stmts")).isEmpty());
  }

  @Test
  void branch_edges_carry_T_and_F_labels() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>)
            SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> edges = (List<Map<String, Object>>) trace.get("edges");
    long labelledEdges = edges.stream().filter(e -> e.containsKey("label")).count();
    assertTrue(
        labelledEdges >= 2, "Expected >=2 labelled edges for if/else, got: " + labelledEdges);
    edges.stream()
        .filter(e -> e.containsKey("label"))
        .forEach(
            e ->
                assertTrue(
                    "T".equals(e.get("label")) || "F".equals(e.get("label")),
                    "label must be T or F, got: " + e.get("label")));
  }

  @Test
  void stmts_carry_positive_line_numbers() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>)
            SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> blocks = (List<Map<String, Object>>) trace.get("blocks");
    blocks.forEach(
        b -> {
          @SuppressWarnings("unchecked")
          List<Map<String, Object>> stmts = (List<Map<String, Object>>) b.get("stmts");
          stmts.forEach(
              s ->
                  assertTrue(
                      (int) s.get("line") > 0, "line must be positive, got: " + s.get("line")));
        });
  }
}
