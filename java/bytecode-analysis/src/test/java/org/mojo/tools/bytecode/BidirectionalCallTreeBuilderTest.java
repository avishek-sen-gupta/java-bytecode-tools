package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.CallTreeEdge;
import org.mojo.tools.bytecode.output.CallTreeNode;

class BidirectionalCallTreeBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  // Seed: OrderService.processOrder
  // Ancestors (callers): OrderController.handleGet
  // Descendants (callees): OrderRepository.findById, OrderService.transform, OrderRepository.save
  private static final String SEED_SIG =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";
  private static final String ANCESTOR_SIG =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";
  private static final String DESCENDANT_SIG =
      "<com.example.app.OrderRepository: java.lang.String findById(int)>";

  private static Map<String, Object> result;

  @BeforeAll
  static void buildOnce() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
  }

  @Test
  @SuppressWarnings("unchecked")
  void seed_method_present_in_nodes() {
    Map<String, CallTreeNode> nodes = (Map<String, CallTreeNode>) result.get("nodes");
    assertTrue(nodes.containsKey(SEED_SIG), "seed method must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void ancestor_present_in_nodes() {
    Map<String, CallTreeNode> nodes = (Map<String, CallTreeNode>) result.get("nodes");
    assertTrue(
        nodes.containsKey(ANCESTOR_SIG), "caller OrderController.handleGet must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void descendant_present_in_nodes() {
    Map<String, CallTreeNode> nodes = (Map<String, CallTreeNode>) result.get("nodes");
    assertTrue(
        nodes.containsKey(DESCENDANT_SIG), "callee OrderRepository.findById must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void no_duplicate_calls() {
    List<CallTreeEdge> calls = (List<CallTreeEdge>) result.get("calls");
    Set<String> keys =
        calls.stream().map(c -> c.fromSig() + "->" + c.to()).collect(Collectors.toSet());
    assertEquals(keys.size(), calls.size(), "no duplicate from->to call edges");
  }

  @Test
  @SuppressWarnings("unchecked")
  void metadata_has_correct_tool_and_seed() {
    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("bidirectional-calltree", metadata.get("tool"));
    assertEquals(SEED_SIG, metadata.get("seed"));
  }
}
