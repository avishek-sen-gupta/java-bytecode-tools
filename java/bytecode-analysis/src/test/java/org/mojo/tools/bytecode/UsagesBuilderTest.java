package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

class UsagesBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Nested
  class FieldMode {

    private static UsagesBuilder builder;

    @BeforeAll
    static void setUp() {
      builder = new UsagesBuilder(new BytecodeTracer(CP, "com.example.app", null));
    }

    @Test
    @SuppressWarnings("unchecked")
    void findsFieldReadAndWriteUsages() {
      Map<String, Object> result = builder.buildForField("com.example.app.OrderService", "repo");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertFalse(usages.isEmpty(), "should find at least one usage");

      // constructor writes to repo
      assertTrue(
          usages.stream().anyMatch(u -> "write".equals(u.get("kind"))),
          "should have at least one write");

      // processOrder and orderExists read repo
      assertTrue(
          usages.stream().anyMatch(u -> "read".equals(u.get("kind"))),
          "should have at least one read");
    }

    @Test
    @SuppressWarnings("unchecked")
    void usageRecordHasRequiredFields() {
      Map<String, Object> result = builder.buildForField("com.example.app.OrderService", "repo");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertFalse(usages.isEmpty(), "expected at least one usage for field lookup");
      Map<String, Object> first = usages.get(0);

      assertTrue(first.containsKey("class"), "must have class");
      assertTrue(first.containsKey("method"), "must have method");
      assertTrue(first.containsKey("method_signature"), "must have method_signature");
      assertTrue(first.containsKey("line"), "must have line");
      assertTrue(first.containsKey("kind"), "must have kind");
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsEmptyUsagesForUnknownField() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "nonExistentField");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertTrue(usages.isEmpty(), "unknown field should yield no usages");
    }

    @Test
    @SuppressWarnings("unchecked")
    void metadataContainsToolClassAndField() {
      Map<String, Object> result = builder.buildForField("com.example.app.OrderService", "repo");

      Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
      assertEquals("usages", metadata.get("tool"));
      assertEquals("com.example.app.OrderService", metadata.get("class"));
      assertEquals("repo", metadata.get("field"));
    }
  }

  @Nested
  class MethodMode {

    private static UsagesBuilder builder;

    @BeforeAll
    static void setUp() {
      builder = new UsagesBuilder(new BytecodeTracer(CP, "com.example.app", null));
    }

    @Test
    @SuppressWarnings("unchecked")
    void findsCallSitesOfMethod() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "findById");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertFalse(usages.isEmpty(), "findById should have callers");

      // processOrder and orderExists both call findById
      assertTrue(
          usages.stream().anyMatch(u -> "processOrder".equals(u.get("method"))),
          "processOrder must appear");
      assertTrue(
          usages.stream().anyMatch(u -> "orderExists".equals(u.get("method"))),
          "orderExists must appear");
    }

    @Test
    @SuppressWarnings("unchecked")
    void allUsagesHaveKindInvoke() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "findById");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertTrue(
          usages.stream().allMatch(u -> "invoke".equals(u.get("kind"))),
          "all method usages must have kind=invoke");
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsEmptyUsagesForUnknownMethod() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "nonExistentMethod");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertTrue(usages.isEmpty(), "unknown method should yield no usages");
    }

    @Test
    @SuppressWarnings("unchecked")
    void metadataContainsToolClassAndMethod() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "findById");

      Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
      assertEquals("usages", metadata.get("tool"));
      assertEquals("com.example.app.OrderRepository", metadata.get("class"));
      assertEquals("findById", metadata.get("method"));
    }
  }
}
