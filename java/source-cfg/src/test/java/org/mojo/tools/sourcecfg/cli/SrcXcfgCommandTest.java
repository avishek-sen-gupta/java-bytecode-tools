package org.mojo.tools.sourcecfg.cli;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.sourcecfg.FixtureCompiler;
import picocli.CommandLine;

class SrcXcfgCommandTest {
  @TempDir Path tmp;

  private final FixtureCompiler fixtures = new FixtureCompiler();

  private record Run(int exit, String err) {}

  private Run run(String... args) {
    StringWriter err = new StringWriter();
    CommandLine cli = new CommandLine(new SrcXcfgCommand());
    cli.setErr(new PrintWriter(err));
    cli.setOut(new PrintWriter(new StringWriter()));
    return new Run(cli.execute(args), err.toString());
  }

  private String dir(String fixture) {
    return fixtures.fixtureDir(fixture).toString();
  }

  @Test
  void writesTheGraphForARoot() throws IOException {
    Path out = tmp.resolve("graph.json");

    Run run = run("--src", dir("program"), "--root", "demo.App#total", "--output", out.toString());
    JsonNode json = new ObjectMapper().readTree(out.toFile());

    assertEquals(0, run.exit(), run.err());
    assertEquals("<demo.App: double total(demo.Shape)>", json.get("root").asText());
    assertTrue(run.err().contains("0 compile errors"), run.err());
    assertTrue(run.err().contains("4 methods with source, 1 opaque"), run.err());
  }

  @Test
  void refusesCodeThatDoesNotCompileUnlessAllowed() throws IOException {
    Path out = tmp.resolve("broken.json");

    Run refused =
        run("--src", dir("broken"), "--root", "demo.Broken#f", "--output", out.toString());
    Run allowed =
        run(
            "--src",
            dir("broken"),
            "--root",
            "demo.Broken#f",
            "--output",
            out.toString(),
            "--allow-errors");
    JsonNode call =
        new ObjectMapper().readTree(out.toFile()).get("nodes").get(2).get("calls").get(0);

    assertEquals(SrcXcfgCommand.COMPILE_ERRORS, refused.exit());
    assertTrue(refused.err().contains("cannot find symbol"), refused.err());
    assertEquals(0, allowed.exit(), allowed.err());
    assertEquals("unresolved", call.get("kind").asText());
  }

  @Test
  void allowErrorsSurvivesUnresolvedResourcesAndStrayJumps() {
    Run resource =
        run(
            "--src",
            dir("broken"),
            "--root",
            "demo.Broken#resource",
            "--output",
            tmp.resolve("r.json").toString(),
            "--allow-errors");
    Run stray =
        run(
            "--src",
            dir("broken"),
            "--root",
            "demo.Broken#stray",
            "--output",
            tmp.resolve("s.json").toString(),
            "--allow-errors");

    assertEquals(0, resource.exit(), resource.err());
    assertEquals(0, stray.exit(), stray.err());
  }

  @Test
  void aDuplicateClassIsLeftOutLoudly() {
    Run run =
        run(
            "--src",
            dir("duplicate"),
            "--root",
            "demo.Page#action",
            "--output",
            tmp.resolve("d.json").toString(),
            "--allow-errors");

    assertEquals(0, run.exit(), run.err());
    assertTrue(run.err().contains("WARNING: 1 class was not entered by javac"), run.err());
    assertTrue(run.err().contains("two/demo/Base.java"), run.err());
    assertTrue(run.err().contains("2 methods with source"), run.err());
  }

  @Test
  void aRootWithNoSourceIsAUsageError() {
    Run run = run("--src", dir("program"), "--root", "demo.App#nope");

    assertEquals(CommandLine.ExitCode.USAGE, run.exit());
    assertTrue(run.err().contains("no method with source"), run.err());
  }
}
