package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

/**
 * {@code --dispatch-scope}'s argument contract, and the guarantee that makes it safe to reach for:
 * on a classpath where every type is project code it must produce the same graph. It is a cost
 * control, not a different analysis.
 *
 * <p>What the option actually does to subtype expansion belongs to {@link
 * org.mojo.tools.bytecode.CachingTypeHierarchy}'s own tests.
 */
class BuildCgDispatchScopeOptionTest {

  private static final String CONTROLLER = "com.example.app.OrderController";

  @TempDir Path tmp;

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  private int runBuildCg(Path out, List<String> prefixes, String... extra) {
    List<String> args = new ArrayList<>();
    for (String p : prefixes) {
      args.add("--prefix");
      args.add(p);
    }
    args.addAll(List.of(fixtureClasses().toString(), "buildcg", "--output", out.toString()));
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

  @Test
  void dispatchScopeProjectRequiresAPrefix() {
    // Without prefixes "the project" would be the whole classpath, so the option would silently
    // mean nothing. Refuse instead of accepting an argument that does not do what it says.
    Path out = tmp.resolve("scoped.json");
    String stderr =
        runCapturingStderr(
            () -> assertNotEquals(0, runBuildCg(out, List.of(), "--dispatch-scope", "project")));
    assertTrue(stderr.contains("requires at least one --prefix"), stderr);
  }

  @Test
  void theDefaultIsUnrestricted() {
    Path out = tmp.resolve("default.json");
    assertEquals(0, runBuildCg(out, List.of("com.example.app")));
    assertTrue(out.toFile().length() > 0);
  }

  @Test
  void anUnknownScopeIsRejected() {
    Path out = tmp.resolve("bogus.json");
    assertNotEquals(
        0,
        runBuildCg(out, List.of("com.example.app"), "--dispatch-scope", "everything"),
        "picocli must reject a value outside the enum rather than fall back to a default");
  }

  @Test
  void dispatchScopeProjectProducesTheSameGraphWhenEveryTypeIsProjectCode() throws Exception {
    // The fixture classpath holds nothing but com.example.app, so restricting expansion to the
    // project cannot change the answer -- which is the guarantee worth pinning.
    Path unrestricted = tmp.resolve("all.json");
    Path scoped = tmp.resolve("project.json");

    assertEquals(0, runBuildCg(unrestricted, List.of("com.example.app")));
    assertEquals(0, runBuildCg(scoped, List.of("com.example.app"), "--dispatch-scope", "project"));

    ObjectMapper mapper = new ObjectMapper();
    assertEquals(
        mapper.readTree(unrestricted.toFile()).get("callees"),
        mapper.readTree(scoped.toFile()).get("callees"));
  }

  @Test
  void aRootedRunTakesTheOptionToo() throws Exception {
    // The cost problem is worst on a whole-program build, but a rooted one walks the same
    // hierarchy, so the option has to compose with --from rather than being silently ignored.
    Path unrestricted = tmp.resolve("rooted-all.json");
    Path scoped = tmp.resolve("rooted-project.json");
    List<String> from = List.of("--from", CONTROLLER, "--from-method", "handleGet");

    assertEquals(
        0, runBuildCg(unrestricted, List.of("com.example.app"), from.toArray(new String[0])));
    List<String> scopedArgs = new ArrayList<>(from);
    scopedArgs.addAll(List.of("--dispatch-scope", "project"));
    assertEquals(
        0, runBuildCg(scoped, List.of("com.example.app"), scopedArgs.toArray(new String[0])));

    ObjectMapper mapper = new ObjectMapper();
    assertEquals(
        mapper.readTree(unrestricted.toFile()).get("callees"),
        mapper.readTree(scoped.toFile()).get("callees"));
  }
}
