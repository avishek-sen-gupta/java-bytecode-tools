package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;
import picocli.CommandLine;
import picocli.CommandLine.ParseResult;

class ReachingConditionsCommandParseTest {

  private static final String FAKE_CLASSPATH = "/tmp/fake";

  private static ReachingConditionsCommand parsedCommand(String... args) {
    ParseResult parseResult = new CommandLine(new CLI()).parseArgs(args);
    return (ReachingConditionsCommand) parseResult.subcommand().commandSpec().userObject();
  }

  @Test
  void cliUsageListsReachingConditionsSubcommand() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(usage.contains("reaching-conditions"), usage);
  }

  @Test
  void parsesRequiredOptions() {
    ReachingConditionsCommand cmd =
        parsedCommand(
            FAKE_CLASSPATH,
            "reaching-conditions",
            "--class",
            "com.example.Foo",
            "--method",
            "bar",
            "--to",
            "42");
    assertEquals("com.example.Foo", cmd.className);
    assertEquals("bar", cmd.methodName);
    assertEquals(42, cmd.sinkLine);
  }

  @Test
  void missingClassFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () -> parsedCommand(FAKE_CLASSPATH, "reaching-conditions", "--method", "bar", "--to", "1"));
  }

  @Test
  void missingMethodFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () ->
            parsedCommand(
                FAKE_CLASSPATH, "reaching-conditions", "--class", "com.example.Foo", "--to", "1"));
  }

  @Test
  void missingToFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () ->
            parsedCommand(
                FAKE_CLASSPATH,
                "reaching-conditions",
                "--class",
                "com.example.Foo",
                "--method",
                "bar"));
  }
}
