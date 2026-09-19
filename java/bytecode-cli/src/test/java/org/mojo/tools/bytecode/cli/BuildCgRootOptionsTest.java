package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

/**
 * {@code --class} exists because a J2EE application has no {@code main}: its entry points are a
 * container's business, so the only way to seed CHA is to name the classes the project owns and let
 * it reach the rest. {@code --from} names one method three ways. Both repeat and both ADD UP — they
 * are not exclusive, because more roots is simply more to start from.
 *
 * <p>Root lists are normally GENERATED, so one entry matching nothing must not sink the run; only
 * an entirely empty resolution is an error.
 */
class BuildCgRootOptionsTest {

  private static final String CONTROLLER = "com.example.app.OrderController";
  private static final String HANDLE_GET =
      "<com.example.app.OrderController: java.lang.String handleGet(int)>";
  private static final String SERVICE_PROCESS =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  /**
   * A line inside handleGet, which starts at line 14 of OrderController.java. The point of the
   * C:line form is picking the method that CONTAINS the line, so any line in its body will do.
   */
  private static final int HANDLE_GET_LINE = 15;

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

  @Test
  void aClassSeedsEveryMethodItDeclares() throws Exception {
    Path out = tmp.resolve("class.json");

    assertEquals(0, runBuildCg(out, "--class", CONTROLLER));
    assertTrue(
        seededFrom(out).stream().allMatch(s -> s.startsWith("<" + CONTROLLER + ":")),
        "every seed comes from the named class: " + seededFrom(out));
    assertTrue(seededFrom(out).contains(HANDLE_GET), seededFrom(out).toString());
  }

  @Test
  void fromNamesOneMethodThreeWays() throws Exception {
    Path bySignature = tmp.resolve("sig.json");
    Path byName = tmp.resolve("name.json");
    Path byLine = tmp.resolve("line.json");

    assertEquals(0, runBuildCg(bySignature, "--from", HANDLE_GET));
    assertEquals(0, runBuildCg(byName, "--from", CONTROLLER + "#handleGet"));
    assertEquals(0, runBuildCg(byLine, "--from", CONTROLLER + ":" + HANDLE_GET_LINE));

    assertEquals(List.of(HANDLE_GET), seededFrom(bySignature));
    assertEquals(
        seededFrom(bySignature), seededFrom(byName), "C#m must resolve to the same one method");
    assertEquals(
        seededFrom(bySignature), seededFrom(byLine), "C:line must resolve to the same one method");
  }

  @Test
  void fromAndClassAddUpRatherThanConflict() throws Exception {
    Path out = tmp.resolve("both.json");

    assertEquals(
        0,
        runBuildCg(out, "--from", SERVICE_PROCESS, "--class", CONTROLLER),
        "both name roots, so there is nothing to be exclusive about");
    assertTrue(seededFrom(out).contains(SERVICE_PROCESS), seededFrom(out).toString());
    assertTrue(seededFrom(out).contains(HANDLE_GET), seededFrom(out).toString());
  }

  @Test
  void repeatedFromOptionsUnion() throws Exception {
    Path out = tmp.resolve("many.json");

    assertEquals(0, runBuildCg(out, "--from", HANDLE_GET, "--from", SERVICE_PROCESS));
    assertEquals(
        List.of(HANDLE_GET, SERVICE_PROCESS).stream().sorted().toList(),
        seededFrom(out).stream().sorted().toList());
  }

  @Test
  void aMalformedFromIsRejectedWithoutAStackTrace() {
    Path out = tmp.resolve("malformed.json");

    String stderr =
        runCapturingStderr(() -> assertNotEquals(0, runBuildCg(out, "--from", "not a spec")));

    assertTrue(stderr.contains("names no method"), stderr);
    assertTrue(stderr.contains("--class"), "it must point at the right option: " + stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }

  @Test
  void aClassMatchingNothingWarnsButDoesNotFail() throws Exception {
    Path out = tmp.resolve("partial.json");

    assertEquals(
        0, runBuildCg(out, "--class", "com.example.app.NoSuchClassAtAll", "--class", CONTROLLER));
    assertTrue(seededFrom(out).contains(HANDLE_GET), seededFrom(out).toString());
  }

  @Test
  void everyRootMatchingNothingFailsWithoutAStackTrace() {
    Path out = tmp.resolve("none.json");

    String stderr =
        runCapturingStderr(
            () ->
                assertNotEquals(0, runBuildCg(out, "--class", "com.example.app.NoSuchClassAtAll")));

    assertTrue(stderr.contains("no root matched"), stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }

  @Test
  void aFromClassThatDoesNotExistFailsWithoutAStackTrace() {
    Path out = tmp.resolve("nosuch.json");

    String stderr =
        runCapturingStderr(
            () ->
                assertNotEquals(
                    0, runBuildCg(out, "--from", "com.example.app.NoSuchClassAtAll#go")));

    assertTrue(stderr.contains("Class not found"), stderr);
    assertFalse(
        stderr.contains("\tat "), "a user-input error must not print a stack trace: " + stderr);
  }

  @Test
  void theRootsAreRecordedSoAConsumerCanRefuseWhatTheGraphCannotAnswer() throws Exception {
    Path seeded = tmp.resolve("seeded.json");
    Path whole = tmp.resolve("whole.json");

    assertEquals(0, runBuildCg(seeded, "--class", CONTROLLER));
    assertEquals(0, runBuildCg(whole));

    assertFalse(seededFrom(seeded).isEmpty(), "a seeded graph must say so");
    assertNull(seededFrom(whole), "absent seededFrom is what marks a whole-program graph");
  }
}
