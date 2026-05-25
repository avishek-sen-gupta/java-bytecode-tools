package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class UsagesHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void field_mode_returns_usages_and_metadata() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/usages",
                  """
{"class":"com.example.app.OrderService","field":"repo"}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("usages"));
          assertTrue(json.has("metadata"));
          assertTrue(json.get("usages").isArray());
        });
  }

  @Test
  void method_mode_returns_usages_and_metadata() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/usages",
                  """
{"class":"com.example.app.OrderRepository","method":"findById"}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("usages"));
          assertTrue(json.has("metadata"));
          assertTrue(json.get("usages").isArray());
        });
  }

  @Test
  void missing_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/usages",
                      """
{"field":"repo"}
""")
                  .code());
        });
  }

  @Test
  void both_field_and_method_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/usages",
                      """
{"class":"com.example.app.OrderService","field":"repo","method":"processOrder"}
""")
                  .code());
        });
  }

  @Test
  void neither_field_nor_method_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/usages",
                      """
{"class":"com.example.app.OrderService"}
""")
                  .code());
        });
  }
}
