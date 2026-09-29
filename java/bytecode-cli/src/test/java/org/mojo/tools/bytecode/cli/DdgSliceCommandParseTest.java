package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import picocli.CommandLine;
import picocli.CommandLine.ParseResult;

class DdgSliceCommandParseTest {

  private static final String FAKE_CLASSPATH = "/tmp/fake";
  private static final String FAKE_METHOD = "<com.example.Foo: void bar()>";

  private static DdgSliceCommand parsedCommand(String... args) {
    ParseResult parseResult = new CommandLine(new CLI()).parseArgs(args);
    return (DdgSliceCommand) parseResult.subcommand().commandSpec().userObject();
  }

  @Test
  void cliUsageListsDdgSliceSubcommand() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(usage.contains("ddg-slice"), usage);
  }

  @Test
  void acceptsNoInputFlagForPipeMode() {
    DdgSliceCommand cmd =
        parsedCommand(FAKE_CLASSPATH, "ddg-slice", "--method", FAKE_METHOD, "--local-var", "r0");
    assertNull(cmd.input);
    assertEquals(FAKE_METHOD, cmd.method);
    assertEquals("r0", cmd.localVar);
  }

  @Test
  void acceptsExplicitInputFlag() {
    DdgSliceCommand cmd =
        parsedCommand(
            FAKE_CLASSPATH,
            "ddg-slice",
            "--input",
            "/tmp/artifact.json",
            "--method",
            FAKE_METHOD,
            "--local-var",
            "r1");
    assertEquals(Path.of("/tmp/artifact.json"), cmd.input);
  }

  @Test
  void resolveReceiverTypesDefaultsToFalse() {
    DdgSliceCommand cmd =
        parsedCommand(FAKE_CLASSPATH, "ddg-slice", "--method", FAKE_METHOD, "--local-var", "r0");
    assertFalse(cmd.resolveReceiverTypes);
  }

  @Test
  void acceptsResolveReceiverTypesFlag() {
    DdgSliceCommand cmd =
        parsedCommand(
            FAKE_CLASSPATH,
            "ddg-slice",
            "--method",
            FAKE_METHOD,
            "--local-var",
            "r0",
            "--resolve-receiver-types");
    assertTrue(cmd.resolveReceiverTypes);
  }
}
