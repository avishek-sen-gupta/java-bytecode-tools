package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class CfgIndexCommandIntegrationTest {

  static final String ORDER_SERVICE_SIG =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  @TempDir static Path sharedDir;

  @TempDir Path outputDir;

  @BeforeAll
  static void buildCallGraph() {
    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                "buildcg",
                "--output",
                sharedDir.resolve("callgraph.json").toString());
    assertEquals(0, exit, "buildcg must succeed before cfg-index tests can run");
  }

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  private Path resolveCallGraph() {
    return sharedDir.resolve("callgraph.json");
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
