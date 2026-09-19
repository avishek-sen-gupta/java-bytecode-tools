package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

/**
 * {@code buildcg-to} is the CLI surface over {@code BackwardCallGraphBuilder}, whose search
 * semantics are already proven equivalent to whole-program CHA elsewhere. This test exercises only
 * the CLI-specific concerns: option wiring, additive union of {@code --to}/{@code --to-seeds}
 * (unlike {@code buildcg}'s mutually-exclusive {@code --from}/{@code --seeds}, because both name
 * targets rather than conflicting roots), and turning the builder's exceptions into a diagnosable
 * non-zero exit rather than a stack trace.
 */
class BuildCgToCommandIntegrationTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
  private static final String SINK_RECORD =
      "<com.example.app.BwSink: java.lang.String record(java.lang.String)>";
  private static final String SINK_STAT = "<com.example.app.BwSink: java.lang.String stat()>";
  private static final String SINK_CLASS = "com.example.app.BwSink";

  @TempDir Path tmp;

  private Path out() {
    return tmp.resolve("backward-cg.json");
  }

  private int run(String... extra) {
    List<String> args = new ArrayList<>(List.of("--prefix", "com.example.app", CP, "buildcg-to"));
    args.addAll(List.of(extra));
    return new CommandLine(new CLI()).execute(args.toArray(new String[0]));
  }

  private String runCapturingStderr(Runnable body) {
    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    PrintStream original = System.err;
    try {
      System.setErr(new PrintStream(captured));
      body.run();
    } finally {
      System.setErr(original);
    }
    return captured.toString();
  }

  private List<String> seededTo(Path json) throws Exception {
    JsonNode node = new ObjectMapper().readTree(json.toFile());
    List<String> targets = new ArrayList<>();
    node.get("seededTo").forEach(n -> targets.add(n.asText()));
    return targets;
  }

  @Test
  void toWithAMethodSignatureSlicesToThatTarget() throws Exception {
    assertEquals(0, run("--to", SINK_RECORD, "--output", out().toString()));
    assertEquals(List.of(SINK_RECORD), seededTo(out()));
  }

  @Test
  void toWithAClassFqcnExpandsToItsBackwardReachableMethods() throws Exception {
    assertEquals(0, run("--to", SINK_CLASS, "--output", out().toString()));

    List<String> targets = seededTo(out());
    assertTrue(targets.contains(SINK_RECORD), "must expand onto record(): " + targets);
    assertTrue(targets.contains(SINK_STAT), "must expand onto stat(): " + targets);
    assertTrue(
        targets.stream().allMatch(t -> t.startsWith("<" + SINK_CLASS + ":")),
        "and nothing outside the class: " + targets);
  }

  @Test
  void toSeedsReadsAFileWithCommentsAndBlanks() throws Exception {
    Path seeds = tmp.resolve("targets.txt");
    Files.writeString(seeds, "# comment\n\n" + SINK_RECORD + "\n");

    assertEquals(0, run("--to-seeds", seeds.toString(), "--output", out().toString()));
    assertEquals(List.of(SINK_RECORD), seededTo(out()));
  }

  @Test
  void toAndToSeedsUnionTheirTargets() throws Exception {
    Path seeds = tmp.resolve("targets.txt");
    Files.writeString(seeds, "# comment\n\n" + SINK_STAT + "\n");

    int code =
        run("--to", SINK_RECORD, "--to-seeds", seeds.toString(), "--output", out().toString());

    assertEquals(0, code);
    assertEquals(List.of(SINK_RECORD, SINK_STAT).stream().sorted().toList(), seededTo(out()));
  }

  @Test
  void neitherToNorToSeedsIsAnError() {
    String stderr = runCapturingStderr(() -> assertNotEquals(0, run("--output", out().toString())));
    assertTrue(
        stderr.contains("--to") && stderr.contains("--to-seeds"),
        "the error must name both options a user could have used: " + stderr);
  }

  @Test
  void aSpecMatchingNothingWarnsButDoesNotFail() throws Exception {
    // A spec resolving to nothing alongside one that resolves is a warning, not a failure -- spec
    // lists are normally generated, and one bad entry must not sink the run.
    assertEquals(
        0,
        run(
            "--to",
            "com.example.app.NoSuchClassAtAll",
            "--to",
            SINK_RECORD,
            "--output",
            out().toString()));
    assertEquals(List.of(SINK_RECORD), seededTo(out()));
  }

  @Test
  void everySpecMatchingNothingIsAnError() throws Exception {
    // An unmatched target is USER INPUT, not a programming error: it must read like the plain
    // "no roots in it" buildcg gives for an empty --seeds file, not like a crash. A stack trace
    // here would tell a user who typo'd a class name that the TOOL is broken.
    String stderr =
        runCapturingStderr(
            () ->
                assertNotEquals(
                    0,
                    run("--to", "com.example.app.NoSuchClassAtAll", "--output", out().toString())));
    assertTrue(stderr.contains("no target matched"), stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }
}
