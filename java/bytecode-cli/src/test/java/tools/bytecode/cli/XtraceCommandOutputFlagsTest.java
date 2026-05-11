package tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;
import picocli.CommandLine;
import picocli.CommandLine.MissingParameterException;
import picocli.CommandLine.UnmatchedArgumentException;

class XtraceCommandOutputFlagsTest {

  private static final String FAKE_CLASSPATH = "/tmp/fake";

  private void parseArgs(String... args) {
    new CommandLine(new CLI()).parseArgs(args);
  }

  @Test
  void rejectsMissingCfgOutput() {
    assertThrows(
        MissingParameterException.class,
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--stmt-ast-output",
                "/tmp/stmt-ast.json"));
  }

  @Test
  void rejectsMissingStmtAstOutput() {
    assertThrows(
        MissingParameterException.class,
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--cfg-output",
                "/tmp/trace.json"));
  }

  @Test
  void rejectsLegacyOutputFlag() {
    assertThrows(
        UnmatchedArgumentException.class,
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--output",
                "/tmp/trace.json",
                "--cfg-output",
                "/tmp/trace.json",
                "--stmt-ast-output",
                "/tmp/stmt-ast.json"));
  }

  @Test
  void acceptsBothOutputFlags() {
    assertDoesNotThrow(
        () ->
            parseArgs(
                FAKE_CLASSPATH,
                "xtrace",
                "--from",
                "com.example.Foo",
                "--from-method",
                "bar",
                "--call-graph",
                "/tmp/cg.json",
                "--cfg-output",
                "/tmp/trace.json",
                "--stmt-ast-output",
                "/tmp/stmt-ast.json"));
  }

  @Test
  void cliUsageExplainsXtraceUsesDedicatedOutputs() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(usage.contains("xtrace requires --cfg-output and --stmt-ast-output"), usage);
  }
}
