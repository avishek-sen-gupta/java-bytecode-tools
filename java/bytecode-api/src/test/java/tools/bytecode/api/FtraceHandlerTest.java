package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class FtraceHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void ftrace_by_method_returns_trace_and_refIndex() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/ftrace",
                  """
                  {"from_class":"com.example.app.OrderService","from_method":"processOrder"}
                  """);
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("trace"), "response must have trace");
          // refIndex is a raw Map key — Jackson SNAKE_CASE does not rename it
          assertTrue(json.has("refIndex"), "response must have refIndex");
          assertTrue(json.get("trace").has("blocks"), "trace must have blocks");
        });
  }

  @Test
  void ftrace_with_expand_refs_returns_empty_refIndex() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/ftrace",
                  """
{"from_class":"com.example.app.OrderService","from_method":"processOrder","expand_refs":true}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(
              json.get("refIndex").isEmpty(), "refIndex must be empty when expand_refs=true");
        });
  }

  @Test
  void ftrace_to_class_and_to_line_combined_returns_200() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/ftrace",
                  """
{"from_class":"com.example.app.OrderService","from_method":"processOrder",\
"to_class":"com.example.app.OrderService","to_line":23}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("trace"));
          assertEquals("com.example.app.OrderService", json.get("trace").get("class").asText());
        });
  }

  @Test
  void ftrace_missing_from_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/ftrace",
                  """
                  {"from_method":"processOrder"}
                  """);
          assertEquals(400, response.code());
        });
  }
}
