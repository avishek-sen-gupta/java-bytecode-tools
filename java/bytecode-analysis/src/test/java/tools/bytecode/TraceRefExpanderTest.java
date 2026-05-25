package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.*;
import org.junit.jupiter.api.Test;

class TraceRefExpanderTest {

  @Test
  @SuppressWarnings("unchecked")
  void expand_replaces_ref_node_with_full_body() {
    Map<String, Object> fullBody = new LinkedHashMap<>();
    fullBody.put("class", "com.example.Bar");
    fullBody.put("method", "baz");
    fullBody.put("methodSignature", "<com.example.Bar: void baz()>");
    fullBody.put("blocks", List.of(Map.of("id", "b0", "stmts", List.of())));
    fullBody.put("children", List.of());

    Map<String, Object> refNode = new LinkedHashMap<>();
    refNode.put("class", "com.example.Bar");
    refNode.put("method", "baz");
    refNode.put("methodSignature", "<com.example.Bar: void baz()>");
    refNode.put("ref", true);
    refNode.put("children", List.of());

    Map<String, Object> root = new LinkedHashMap<>();
    root.put("class", "com.example.Foo");
    root.put("method", "qux");
    root.put("methodSignature", "<com.example.Foo: void qux()>");
    root.put("blocks", List.of());
    root.put("children", List.of(refNode));

    Map<String, Object> envelope = new LinkedHashMap<>();
    envelope.put("trace", root);
    envelope.put("refIndex", Map.of("<com.example.Bar: void baz()>", fullBody));

    Map<String, Object> result = new TraceRefExpander().expand(envelope);

    Map<String, Object> resultTrace = (Map<String, Object>) result.get("trace");
    List<Map<String, Object>> children = (List<Map<String, Object>>) resultTrace.get("children");
    assertEquals(1, children.size());
    Map<String, Object> expandedChild = children.get(0);
    assertFalse(expandedChild.containsKey("ref"), "expanded node must not have ref=true");
    assertTrue(expandedChild.containsKey("blocks"), "expanded node must have blocks");

    Map<?, ?> refIndex = (Map<?, ?>) result.get("refIndex");
    assertTrue(refIndex.isEmpty(), "refIndex must be empty after expansion");
  }

  @Test
  @SuppressWarnings("unchecked")
  void expand_does_not_infinite_loop_on_cycle() {
    Map<String, Object> bodyA = new LinkedHashMap<>();
    bodyA.put("methodSignature", "sigA");
    bodyA.put(
        "children", List.of(Map.of("methodSignature", "sigB", "ref", true, "children", List.of())));

    Map<String, Object> bodyB = new LinkedHashMap<>();
    bodyB.put("methodSignature", "sigB");
    bodyB.put(
        "children", List.of(Map.of("methodSignature", "sigA", "ref", true, "children", List.of())));

    Map<String, Object> envelope = new LinkedHashMap<>();
    envelope.put("trace", bodyA);
    envelope.put("refIndex", Map.of("sigA", bodyA, "sigB", bodyB));

    assertDoesNotThrow(() -> new TraceRefExpander().expand(envelope));
  }
}
