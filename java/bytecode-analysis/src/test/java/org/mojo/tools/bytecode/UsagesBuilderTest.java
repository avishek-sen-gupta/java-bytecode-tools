package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.UsageEntry;

class UsagesBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Nested
  class FieldMode {

    private static UsagesBuilder builder;

    @BeforeAll
    static void setUp() {
      builder = new UsagesBuilder(new BytecodeTracer(CP, List.of("com.example.app"), null));
    }

    @Test
    @SuppressWarnings("unchecked")
    void findsFieldReadAndWriteUsages() {
      Map<String, Object> result = builder.buildForField("com.example.app.OrderService", "repo");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
      assertFalse(usages.isEmpty(), "should find at least one usage");

      // constructor writes to repo
      assertTrue(
          usages.stream().anyMatch(u -> "write".equals(u.kind())),
          "should have at least one write");

      // processOrder and orderExists read repo
      assertTrue(
          usages.stream().anyMatch(u -> "read".equals(u.kind())), "should have at least one read");
    }

    @Test
    @SuppressWarnings("unchecked")
    void usageRecordHasRequiredFields() {
      Map<String, Object> result = builder.buildForField("com.example.app.OrderService", "repo");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
      assertFalse(usages.isEmpty(), "expected at least one usage for field lookup");
      UsageEntry first = usages.get(0);

      assertNotNull(first.className(), "must have class");
      assertNotNull(first.method(), "must have method");
      assertNotNull(first.methodSig(), "must have method_signature");
      assertTrue(first.line() >= 0, "must have line");
      assertNotNull(first.kind(), "must have kind");
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsEmptyUsagesForUnknownField() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "nonExistentField");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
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
      builder = new UsagesBuilder(new BytecodeTracer(CP, List.of("com.example.app"), null));
    }

    @Test
    @SuppressWarnings("unchecked")
    void findsCallSitesOfMethod() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "findById");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
      assertFalse(usages.isEmpty(), "findById should have callers");

      // processOrder and orderExists both call findById
      assertTrue(
          usages.stream().anyMatch(u -> "processOrder".equals(u.method())),
          "processOrder must appear");
      assertTrue(
          usages.stream().anyMatch(u -> "orderExists".equals(u.method())),
          "orderExists must appear");
    }

    @Test
    @SuppressWarnings("unchecked")
    void allUsagesHaveKindInvoke() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "findById");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
      assertTrue(
          usages.stream().allMatch(u -> "invoke".equals(u.kind())),
          "all method usages must have kind=invoke");
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsEmptyUsagesForUnknownMethod() {
      Map<String, Object> result =
          builder.buildForMethod("com.example.app.OrderRepository", "nonExistentMethod");

      List<UsageEntry> usages = (List<UsageEntry>) result.get("usages");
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
