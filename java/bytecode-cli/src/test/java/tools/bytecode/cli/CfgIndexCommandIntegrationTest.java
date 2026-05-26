package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class CfgIndexCommandIntegrationTest {

  static final String ORDER_SERVICE_SIG =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  @TempDir Path outputDir;

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  /**
   * Resolve the pre-built callgraph from the main worktree. Falls back to the local test-fixtures
   * target if it happens to exist (e.g., after running E2E tests in the worktree).
   */
  private Path resolveCallGraph() {
    Path local = Paths.get("../../test-fixtures/target/callgraph.json").toAbsolutePath();
    if (Files.exists(local)) {
      return local;
    }
    // Main worktree's pre-built artifact (always present after any E2E run on main)
    Path mainWorktree =
        Paths.get(
                "../../test-fixtures/classes/../../../java-bytecode-tools/test-fixtures/target/callgraph.json")
            .toAbsolutePath();
    if (Files.exists(mainWorktree)) {
      return mainWorktree;
    }
    // Fallback: well-known absolute path used by CI / local dev
    return Paths.get(
            System.getProperty("user.home"),
            "code/java-bytecode-tools/test-fixtures/target/callgraph.json")
        .toAbsolutePath();
  }

  private int runCfgIndex(Path cgPath, Path cfgOutput) {
    return new CommandLine(new CLI())
        .execute(
            "--prefix",
            "com.example.app",
            fixtureClasses().toString(),
            "cfg-index",
            "--call-graph",
            cgPath.toString(),
            "--cfg-output",
            cfgOutput.toString());
  }

  @SuppressWarnings("unchecked")
  @Test
  void outputHasNoTraceKey() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    assertFalse(output.containsKey("trace"), "Output must NOT contain 'trace' key");
  }

  @SuppressWarnings("unchecked")
  @Test
  void refIndexContainsOrderServiceMethod() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");
    assertNotNull(refIndex, "Output must have 'refIndex'");
    assertTrue(
        refIndex.containsKey(ORDER_SERVICE_SIG),
        "refIndex must contain " + ORDER_SERVICE_SIG + "; keys: " + refIndex.keySet());
  }

  @SuppressWarnings("unchecked")
  @Test
  void eachRefIndexEntryHasRequiredFields() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");
    assertFalse(refIndex.isEmpty(), "refIndex must not be empty");

    for (Map.Entry<String, Object> entry : refIndex.entrySet()) {
      Map<String, Object> methodCfg = (Map<String, Object>) entry.getValue();
      String sig = entry.getKey();
      assertTrue(methodCfg.containsKey("blocks"), sig + " missing 'blocks'");
      assertTrue(methodCfg.containsKey("edges"), sig + " missing 'edges'");
      assertTrue(methodCfg.containsKey("traps"), sig + " missing 'traps'");
      assertTrue(methodCfg.containsKey("children"), sig + " missing 'children'");
    }
  }

  @SuppressWarnings("unchecked")
  @Test
  void stmtAstSidecarHasRequiredFields() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");
    Path astOutput = outputDir.resolve("stmt-ast.json");

    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--call-graph",
                cgPath.toString(),
                "--cfg-output",
                cfgOutput.toString(),
                "--stmt-ast-output",
                astOutput.toString());
    assertEquals(0, exit, "cfg-index with --stmt-ast-output should exit 0");

    Map<String, Object> sidecar = new ObjectMapper().readValue(astOutput.toFile(), Map.class);
    assertFalse(sidecar.isEmpty(), "stmt-ast sidecar must not be empty");

    Map<String, Object> entry = (Map<String, Object>) sidecar.values().iterator().next();
    assertTrue(entry.containsKey("stmtKind"), "entry must have stmtKind");
    assertTrue(entry.containsKey("ast"), "entry must have ast");
    assertTrue(entry.containsKey("sourceNames"), "entry must have sourceNames");
    assertTrue(entry.containsKey("methodSignature"), "entry must have methodSignature");
    assertTrue(entry.containsKey("line"), "entry must have line");
    assertTrue(entry.containsKey("jimple"), "entry must have jimple");
  }

  @Test
  void stmtAstSidecarNotWrittenWhenFlagAbsent() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");
    Path astOutput = outputDir.resolve("stmt-ast.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit);
    assertFalse(Files.exists(astOutput), "sidecar must not be written when flag is absent");
  }

  @SuppressWarnings("unchecked")
  @Test
  void atLeastOneEntryHasRefChild() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");

    boolean foundRefChild =
        refIndex.values().stream()
            .map(v -> (Map<String, Object>) v)
            .flatMap(m -> ((List<Map<String, Object>>) m.get("children")).stream())
            .anyMatch(child -> Boolean.TRUE.equals(child.get("ref")));

    assertTrue(foundRefChild, "At least one refIndex entry must have a child with ref==true");
  }
}
