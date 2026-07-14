package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

/**
 * buildcg's {@code --from-method} resolves by NAME within a class, which can be ambiguous when the
 * class has overloads ({@link org.mojo.tools.bytecode.MethodResolver#resolveByName}); {@code
 * --from-line} always picks exactly one method because it selects by source position. {@code
 * OverloadFixture} exists precisely so these two paths have a fixture-level overload to exercise:
 * {@code process(int)} and {@code process(String)} call disjoint helper chains, so seeding by the
 * wrong one is observable in the resulting graph, not just in an error message.
 */
class BuildCgCommandIntegrationTest {

  private static final String OVERLOAD_CLASS = "com.example.app.OverloadFixture";
  private static final String OVERLOAD_INT_SIG =
      "<com.example.app.OverloadFixture: java.lang.String process(int)>";
  private static final String VIA_INT =
      "<com.example.app.OverloadFixture: java.lang.String viaInt(int)>";

  @TempDir Path outputDir;

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  private int runBuildCg(Path out, String... extra) {
    List<String> args =
        new java.util.ArrayList<>(
            List.of(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "buildcg",
                "--output",
                out.toString()));
    args.addAll(List.of(extra));
    return new CommandLine(new CLI()).execute(args.toArray(new String[0]));
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> readJson(Path json) throws Exception {
    return new ObjectMapper().readValue(json.toFile(), Map.class);
  }

  @SuppressWarnings("unchecked")
  private Set<String> calleesOf(Path cgJson) throws Exception {
    Map<String, Object> callees = (Map<String, Object>) readJson(cgJson).get("callees");
    Set<String> allNodes = new java.util.LinkedHashSet<>(callees.keySet());
    callees.values().forEach(v -> allNodes.addAll((List<String>) v));
    return allNodes;
  }

  @SuppressWarnings("unchecked")
  private Set<String> callerKeysOf(Path cgJson) throws Exception {
    return ((Map<String, Object>) readJson(cgJson).get("callees")).keySet();
  }

  /**
   * An overloaded {@code --from-method} name must fail loudly and NAME BOTH candidates, so a user
   * learns how to disambiguate (with {@code --from-line}) instead of silently seeding from the
   * wrong overload -- or, worse, from every overload.
   */
  @Test
  void ambiguousFromMethodFailsAndListsBothCandidates() {
    Path out = outputDir.resolve("ambiguous.json");

    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    PrintStream originalErr = System.err;
    int exit;
    try {
      System.setErr(new PrintStream(captured));
      exit = runBuildCg(out, "--from", OVERLOAD_CLASS, "--from-method", "process");
    } finally {
      System.setErr(originalErr);
    }
    String stderr = captured.toString();

    assertNotEquals(0, exit, "ambiguous --from-method must fail");
    assertTrue(stderr.contains("Ambiguous"), "must say it's ambiguous: " + stderr);
    assertTrue(stderr.contains("process(int)"), "must name the int overload: " + stderr);
    assertTrue(
        stderr.contains("process(java.lang.String)"), "must name the String overload: " + stderr);
    assertTrue(stderr.contains("--from-line"), "must suggest how to disambiguate: " + stderr);
  }

  /**
   * {@code --from-line} on a line inside {@code process(int)} must select exactly that overload --
   * the same one the full signature would -- proving line-based resolution disambiguates where
   * name-based resolution cannot (that path is ambiguous, per the test above).
   */
  @Test
  void fromLineDisambiguatesToTheSameGraphAsFullSignature() throws Exception {
    Path whole = outputDir.resolve("whole.json");
    Path byLine = outputDir.resolve("by-line.json");

    assertEquals(0, runBuildCg(whole));
    @SuppressWarnings("unchecked")
    Map<String, Object> methodLines = (Map<String, Object>) readJson(whole).get("methodLines");
    @SuppressWarnings("unchecked")
    Map<String, Object> intRange = (Map<String, Object>) methodLines.get(OVERLOAD_INT_SIG);
    int line = (Integer) intRange.get("line_start");

    assertEquals(
        0, runBuildCg(byLine, "--from", OVERLOAD_CLASS, "--from-line", String.valueOf(line)));

    // Ground truth: seed directly by the full signature, bypassing --from-method (which is
    // ambiguous for "process", per the test above).
    org.mojo.tools.bytecode.CallGraphBuilder builder =
        new org.mojo.tools.bytecode.CallGraphBuilder(
            new org.mojo.tools.bytecode.BytecodeTracer(
                fixtureClasses().toString(), List.of("com.example.app"), null));
    var bySigResult = builder.buildCallGraph(OVERLOAD_INT_SIG);

    Set<String> byLineNodes = calleesOf(byLine);
    assertTrue(byLineNodes.contains(OVERLOAD_INT_SIG), "must contain the seeded root");
    assertTrue(byLineNodes.contains(VIA_INT), "must reach process(int)'s own callee");
    assertEquals(
        bySigResult.graph().keySet(),
        callerKeysOf(byLine),
        "--from-line must yield the identical caller set as seeding by the full signature");
  }
}
