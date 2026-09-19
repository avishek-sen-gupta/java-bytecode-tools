package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

/**
 * {@code --seeds} exists because a J2EE application has no {@code main}: its entry points are a
 * container's business, so the only way to seed CHA is to name the classes the project owns and let
 * it reach the rest. The file format therefore has to survive being GENERATED — blank lines, {@code
 * #} comments and duplicates all come free with that — and one bad line in a generated list must
 * not sink the run.
 */
class BuildCgSeedsOptionTest {

  private static final String CONTROLLER = "com.example.app.OrderController";
  private static final String HANDLE_GET =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";

  @TempDir Path tmp;

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  private int runBuildCg(Path out, String... extra) {
    List<String> args =
        new ArrayList<>(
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

  @SuppressWarnings("unchecked")
  private List<String> seededFrom(Path cgJson) throws Exception {
    Map<String, Object> json = new ObjectMapper().readValue(cgJson.toFile(), Map.class);
    return (List<String>) json.get("seededFrom");
  }

  private Path seedFile(String... lines) throws Exception {
    Path f = tmp.resolve("seeds.txt");
    Files.write(f, List.of(lines));
    return f;
  }

  @Test
  void aSeedFileOfClassNamesSeedsEveryMethodOfEachClass() throws Exception {
    Path out = tmp.resolve("cg.json");
    assertEquals(0, runBuildCg(out, "--seeds", seedFile(CONTROLLER).toString()));

    List<String> seeds = seededFrom(out);
    assertTrue(seeds.contains(HANDLE_GET), "must seed the class's methods: " + seeds);
    assertTrue(
        seeds.stream().allMatch(s -> s.startsWith("<" + CONTROLLER + ":")),
        "and nothing else: " + seeds);
  }

  @Test
  void blanksCommentsAndDuplicatesAreIgnored() throws Exception {
    Path plain = tmp.resolve("plain.json");
    Path messy = tmp.resolve("messy.json");
    assertEquals(0, runBuildCg(plain, "--seeds", seedFile(CONTROLLER).toString()));

    Path noisy = tmp.resolve("noisy.txt");
    Files.write(
        noisy,
        List.of("# generated, do not edit", "", "  " + CONTROLLER + "  ", CONTROLLER, "   "));
    assertEquals(0, runBuildCg(messy, "--seeds", noisy.toString()));

    assertEquals(
        seededFrom(plain), seededFrom(messy), "a generated seed file must survive its own noise");
  }

  @Test
  void aSeedFileWithNoUsableLineFails() throws Exception {
    Path out = tmp.resolve("empty.json");
    Path empty = tmp.resolve("empty.txt");
    Files.write(empty, List.of("# nothing but a comment", ""));

    String stderr =
        runCapturingStderr(() -> assertNotEquals(0, runBuildCg(out, "--seeds", empty.toString())));
    assertTrue(stderr.contains("no roots in it"), stderr);
  }

  @Test
  void aSeedFileMatchingNothingFailsWithoutAStackTrace() throws Exception {
    // A typo'd class name is USER INPUT, not a defect. buildcg-to was fixed for this (afa8257);
    // buildcg kept printing a stack trace after its own Error: line, which tells a user who
    // mistyped a seed that the TOOL is broken.
    Path out = tmp.resolve("unmatched.json");
    Path seeds = seedFile("com.example.app.NoSuchClassAtAll");

    String stderr =
        runCapturingStderr(() -> assertNotEquals(0, runBuildCg(out, "--seeds", seeds.toString())));

    assertTrue(
        stderr.contains("no root matched"), "the message must say what went wrong: " + stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }

  @Test
  void aFromClassThatDoesNotExistFailsWithoutAStackTrace() throws Exception {
    // The same user error as an unmatched seed, by a different route: MethodResolver's "not found"
    // failures are bad arguments, not defects, and must read that way.
    Path out = tmp.resolve("nosuch.json");

    String stderr =
        runCapturingStderr(
            () ->
                assertNotEquals(
                    0,
                    runBuildCg(
                        out, "--from", "com.example.app.NoSuchClassAtAll", "--from-method", "go")));

    assertTrue(stderr.contains("Class not found"), "the message must name the class: " + stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }

  @Test
  void seedsAndFromAreMutuallyExclusive() throws Exception {
    Path out = tmp.resolve("both.json");
    Path seeds = seedFile(CONTROLLER);

    // A well-formed --from, so the failure can only be the exclusivity rule and not RootOptions'
    // own "--from requires exactly one of --from-method or --from-line".
    String stderr =
        runCapturingStderr(
            () ->
                assertNotEquals(
                    0,
                    runBuildCg(
                        out,
                        "--seeds",
                        seeds.toString(),
                        "--from",
                        CONTROLLER,
                        "--from-method",
                        "handleGet")));
    assertTrue(stderr.contains("mutually exclusive"), stderr);
  }

  @Test
  void theSeedsAreRecordedSoAConsumerCanRefuseWhatTheGraphCannotAnswer() throws Exception {
    // A seeded graph holds only what its roots reached, so every downstream tool has to be able to
    // tell that it is seeded — an absence in it is not evidence of an absence in the program.
    Path out = tmp.resolve("recorded.json");
    assertEquals(0, runBuildCg(out, "--seeds", seedFile(HANDLE_GET).toString()));

    assertEquals(List.of(HANDLE_GET), seededFrom(out));
  }

  @Test
  void aWholeProgramRunRecordsNoSeeds() throws Exception {
    Path out = tmp.resolve("whole.json");
    assertEquals(0, runBuildCg(out));

    List<String> seeds = seededFrom(out);
    assertTrue(seeds == null || seeds.isEmpty(), "absent or empty is how whole-program reads");
  }
}
