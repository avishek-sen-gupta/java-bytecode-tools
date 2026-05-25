package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class RevCallTreeHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void rev_calltree_returns_nodes_calls_metadata() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/rev-calltree",
                  """
{"to_class":"com.example.app.OrderService","to_method":"processOrder","max_depth":5,"max_chains":10}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("nodes"));
          assertTrue(json.has("calls"));
          assertTrue(json.has("metadata"));
        });
  }

  @Test
  void rev_calltree_missing_to_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/rev-calltree",
                      """
                      {"to_method":"processOrder"}
                      """)
                  .code());
        });
  }
}
