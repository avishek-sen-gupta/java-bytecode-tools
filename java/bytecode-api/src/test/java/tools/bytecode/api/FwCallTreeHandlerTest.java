package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class FwCallTreeHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void fw_calltree_returns_nodes_calls_metadata() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/fw-calltree",
                  """
                  {"from_class":"com.example.app.OrderService","from_method":"processOrder"}
                  """);
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("nodes"));
          assertTrue(json.has("calls"));
          assertTrue(json.has("metadata"));
          assertFalse(json.get("nodes").isEmpty());
        });
  }

  @Test
  void fw_calltree_missing_from_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/fw-calltree",
                      """
                      {"from_method":"processOrder"}
                      """)
                  .code());
        });
  }
}
