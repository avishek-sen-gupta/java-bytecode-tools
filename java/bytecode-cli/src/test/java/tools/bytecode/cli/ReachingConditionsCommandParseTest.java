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
  void allRequiredOptionsParsed() {
    ReachingConditionsCommand cmd =
        parsedCommand(
            FAKE_CLASSPATH,
            "reaching-conditions",
            "--from",
            "com.example.Foo",
            "--method",
            "bar",
            "--to-line",
            "42");
    assertEquals("com.example.Foo", cmd.fromClass);
    assertEquals("bar", cmd.method);
    assertEquals(42, cmd.toLine);
  }

  @Test
  void missingFromFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () ->
            parsedCommand(
                FAKE_CLASSPATH, "reaching-conditions", "--method", "bar", "--to-line", "10"));
  }

  @Test
  void missingMethodFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () ->
            parsedCommand(
                FAKE_CLASSPATH,
                "reaching-conditions",
                "--from",
                "com.example.Foo",
                "--to-line",
                "10"));
  }

  @Test
  void missingToLineFails() {
    assertThrows(
        CommandLine.MissingParameterException.class,
        () ->
            parsedCommand(
                FAKE_CLASSPATH,
                "reaching-conditions",
                "--from",
                "com.example.Foo",
                "--method",
                "bar"));
  }
}
