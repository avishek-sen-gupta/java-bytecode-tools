package tools.bytecode.api;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import io.javalin.Javalin;
import io.javalin.testtools.JavalinTest;
import java.nio.file.Paths;
import org.junit.jupiter.api.Test;
import tools.bytecode.BytecodeTracer;

class DdgLocalVarScopedHandlerTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private Javalin app() {
    return ApiServer.create(new AnalysisContext(new BytecodeTracer(CP, "com.example.app", null)));
  }

  @Test
  void ddg_local_var_scoped_returns_nodes_and_edges() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          var response =
              client.post(
                  "/ddg-local-var-scoped",
                  """
{
  "entry_class": "com.example.app.VarReassignService",
  "entry_method": "sanitize",
  "seed_method": "<com.example.app.VarReassignService: java.lang.String sanitize(java.lang.String)>",
  "local_var": "value",
  "unbounded": false
}
""");
          assertEquals(200, response.code());
          JsonNode json = ApiServer.MAPPER.readTree(response.body().string());
          assertTrue(json.has("nodes"), "response must have nodes");
          assertTrue(json.has("edges"), "response must have edges");
        });
  }

  @Test
  void ddg_local_var_scoped_missing_entry_class_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/ddg-local-var-scoped",
                      """
                      {"entry_method":"sanitize","seed_method":"sig","local_var":"value"}
                      """)
                  .code());
        });
  }

  @Test
  void ddg_local_var_scoped_missing_entry_method_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/ddg-local-var-scoped",
                      """
{"entry_class":"com.example.app.VarReassignService","seed_method":"sig","local_var":"value"}
""")
                  .code());
        });
  }

  @Test
  void ddg_local_var_scoped_missing_seed_method_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/ddg-local-var-scoped",
                      """
{"entry_class":"com.example.app.VarReassignService","entry_method":"sanitize","local_var":"value"}
""")
                  .code());
        });
  }

  @Test
  void ddg_local_var_scoped_missing_local_var_returns_400() {
    JavalinTest.test(
        app(),
        (server, client) -> {
          assertEquals(
              400,
              client
                  .post(
                      "/ddg-local-var-scoped",
                      """
{"entry_class":"com.example.app.VarReassignService","entry_method":"sanitize","seed_method":"sig"}
""")
                  .code());
        });
  }
}
