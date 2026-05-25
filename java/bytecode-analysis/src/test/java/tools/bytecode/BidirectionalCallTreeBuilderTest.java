package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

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

  @Test
  @SuppressWarnings("unchecked")
  void seed_method_present_in_nodes() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    Map<String, Object> result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertTrue(nodes.containsKey(SEED_SIG), "seed method must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void ancestor_present_in_nodes() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    Map<String, Object> result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertTrue(
        nodes.containsKey(ANCESTOR_SIG), "caller OrderController.handleGet must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void descendant_present_in_nodes() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    Map<String, Object> result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
    Map<String, Object> nodes = (Map<String, Object>) result.get("nodes");
    assertTrue(
        nodes.keySet().stream()
            .anyMatch(s -> s.contains("OrderRepository") && s.contains("findById")),
        "at least one callee of processOrder must be in nodes");
  }

  @Test
  @SuppressWarnings("unchecked")
  void no_duplicate_calls() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    Map<String, Object> result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
    List<Map<String, Object>> calls = (List<Map<String, Object>>) result.get("calls");
    Set<String> keys =
        calls.stream().map(c -> c.get("from") + "->" + c.get("to")).collect(Collectors.toSet());
    assertEquals(keys.size(), calls.size(), "no duplicate from->to call edges");
  }

  @Test
  @SuppressWarnings("unchecked")
  void metadata_has_correct_tool_and_seed() {
    var tracer = new BytecodeTracer(CP, "com.example.app", null);
    Map<String, Object> result = new BidirectionalCallTreeBuilder(tracer).build(SEED_SIG);
    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("bidirectional-calltree", metadata.get("tool"));
    assertEquals(SEED_SIG, metadata.get("seed"));
  }
}
