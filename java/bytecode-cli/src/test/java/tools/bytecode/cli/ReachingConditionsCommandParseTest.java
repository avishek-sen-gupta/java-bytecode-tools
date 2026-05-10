package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Path;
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
  void noInputOptionParsesWithoutError() {
    assertDoesNotThrow(() -> parsedCommand(FAKE_CLASSPATH, "reaching-conditions"));
  }

  @Test
  void inputOptionIsParsed() {
    ReachingConditionsCommand cmd =
        parsedCommand(FAKE_CLASSPATH, "reaching-conditions", "--input", "/tmp/slice.json");
    assertEquals(Path.of("/tmp/slice.json"), cmd.input);
  }

  @Test
  void parseMethodName_extractsMethodFromSignature() {
    assertEquals(
        "bar", ReachingConditionsCommand.parseMethodName("<com.example.Foo: void bar(int)>"));
  }

  @Test
  void parseMethodName_noArgMethod() {
    assertEquals(
        "run", ReachingConditionsCommand.parseMethodName("<com.example.Runner: void run()>"));
  }

  @Test
  void parseMethodName_constructorStyle() {
    assertEquals(
        "<init>", ReachingConditionsCommand.parseMethodName("<com.example.Foo: void <init>()>"));
  }
}
