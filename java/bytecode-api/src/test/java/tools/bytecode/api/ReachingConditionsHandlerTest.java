package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class ReachingConditionsHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void reaching_conditions_returns_path_array() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/reaching-conditions",
                  """
{"from_class":"com.example.app.OrderService","from_method":"processOrder","to_line":23}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.isArray(), "response must be a JSON array of paths");
        });
  }

  @Test
  void reaching_conditions_missing_from_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/reaching-conditions",
                      """
                      {"from_method":"processOrder","to_line":20}
                      """)
                  .code());
        });
  }
}
