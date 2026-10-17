package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayOutputStream;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * Covers -Dlogging.agent.output: destination is orthogonal to format, the [J] prefix belongs to
 * the stderr sink rather than to the event, and stderr carries no events once a file sink is open.
 */
class FileSinkTest {

  private static final String TID = ",\"tid\":" + Thread.currentThread().threadId();

  @TempDir Path tmp;

  private static final String THREAD =
      "{\"t\":\"thread\"" + TID + ",\"name\":\"" + Thread.currentThread().getName() + "\"}";
  private static final String LOCATION = "com.example.MyClass::myMethod";
  private static final String DESC = "(I)Ljava/lang/String;";

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    LoggingAgent.ANNOUNCED.set(false);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
  }

  @AfterEach
  void tearDown() {
    LoggingAgent.closeSink();
    System.setErr(realErr);
    System.clearProperty("logging.agent.branch");
    System.clearProperty("logging.agent.trace");
    System.clearProperty("logging.agent.json");
    LoggingAgent.DEPTH.set(0);
  }

  // --- JSON to a file: bare NDJSON, no framing ---

  @Test
  void json_events_are_written_to_the_file_without_the_stderr_prefix() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");
    Path out = tmp.resolve("trace.ndjson");
    LoggingAgent.openSink(out);

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);
    LoggingAgent.closeSink();

    assertEquals(
        List.of(
            THREAD,
            "{\"t\":\"branch\"" + TID + ",\"cls\":\"com.example.MyClass\",\"m\":\"myMethod\",\"l\":58,\"site\":0,"
                + "\"op\":\"IFEQ\",\"val\":0,\"taken\":true,\"targetLine\":60,\"depth\":0}"),
        Files.readAllLines(out));
  }

  @Test
  void every_file_line_is_standalone_json() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");
    Path out = tmp.resolve("trace.ndjson");
    LoggingAgent.openSink(out);

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);
    LoggingAgent.logCmpBranch(10, 6, LOCATION, 111, "IF_ICMPNE", 113, 0);
    LoggingAgent.logTableSwitch(2, LOCATION, 72, 1, 3, 78, 0);
    LoggingAgent.closeSink();

    List<String> lines = Files.readAllLines(out);
    assertEquals(4, lines.size());
    lines.forEach(
        l -> {
          assertTrue(l.startsWith("{") && l.endsWith("}"), "not a bare JSON object: " + l);
          assertFalse(l.contains("[J]"), "file line carries stderr framing: " + l);
        });
  }

  // --- text mode to a file: the human tags are the format, and they stay ---

  @Test
  void text_mode_events_are_written_to_the_file_with_their_human_tags() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    Path out = tmp.resolve("trace.log");
    LoggingAgent.openSink(out);

    LoggingAgent.logTableSwitch(2, LOCATION, 72, 1, 3, 78, 0);
    LoggingAgent.closeSink();

    assertEquals(
        List.of("[Branch] " + LOCATION + ":72 TABLESWITCH key=2 → ARM 1 @D=0 T=" + Thread.currentThread().threadId()),
        Files.readAllLines(out));
  }

  @Test
  void line_trace_events_reach_the_file() throws IOException {
    System.setProperty("logging.agent.trace", "true");
    Path out = tmp.resolve("trace.log");
    LoggingAgent.openSink(out);

    LoggingAgent.logLine(LOCATION, 42, 0);
    LoggingAgent.closeSink();

    assertEquals(List.of("[Trace] " + LOCATION + ":42 @D=0 T=" + Thread.currentThread().threadId()), Files.readAllLines(out));
  }

  // --- the sink is exclusive ---

  @Test
  void no_events_reach_stderr_while_a_file_sink_is_open() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");
    Path out = tmp.resolve("trace.ndjson");
    LoggingAgent.openSink(out);

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);
    LoggingAgent.logEnter(LOCATION, DESC);
    LoggingAgent.logExit(LOCATION, DESC);
    LoggingAgent.closeSink();

    assertEquals("", captured.toString(StandardCharsets.UTF_8));
    assertEquals(4, Files.readAllLines(out).size());
  }

  @Test
  void diagnostics_still_go_to_stderr_while_a_file_sink_is_open() throws IOException {
    Path out = tmp.resolve("trace.ndjson");
    LoggingAgent.openSink(out);

    // Diagnostics are plain System.err writes and must not be captured by the sink.
    System.err.println("[LoggingAgent] skipped com/example/Big (bytecode too large)");
    LoggingAgent.closeSink();

    assertTrue(captured.toString(StandardCharsets.UTF_8).contains("[LoggingAgent] skipped"));
    assertEquals(List.of(), Files.readAllLines(out));
  }

  // --- buffering ---

  @Test
  void buffered_events_are_flushed_by_close() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");
    Path out = tmp.resolve("trace.ndjson");
    LoggingAgent.openSink(out);

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);
    assertEquals(List.of(), Files.readAllLines(out), "expected the write to still be buffered");

    LoggingAgent.closeSink();
    assertEquals(2, Files.readAllLines(out).size());
  }

  // --- no defensive handling: a bad path fails loudly ---

  @Test
  void opening_an_unwritable_path_throws() {
    Path unwritable = tmp.resolve("no-such-dir").resolve("trace.ndjson");
    assertThrows(FileNotFoundException.class, () -> LoggingAgent.openSink(unwritable));
  }

  // --- default sink is unchanged ---

  @Test
  void without_a_file_sink_json_events_keep_the_stderr_prefix() {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);

    assertEquals(
        List.of(
            "[J] " + THREAD,
            "[J] {\"t\":\"branch\"" + TID + ",\"cls\":\"com.example.MyClass\",\"m\":\"myMethod\",\"l\":58,\"site\":0,"
                + "\"op\":\"IFEQ\",\"val\":0,\"taken\":true,\"targetLine\":60,\"depth\":0}"),
        stderrLines());
  }

  @Test
  void without_a_file_sink_text_events_still_go_to_stderr() {
    System.setProperty("logging.agent.branch", "true");

    LoggingAgent.logTableSwitch(2, LOCATION, 72, 1, 3, 78, 0);

    assertEquals(
        List.of("[Branch] " + LOCATION + ":72 TABLESWITCH key=2 → ARM 1 @D=0 T=" + Thread.currentThread().threadId()), stderrLines());
  }

  @Test
  void closing_restores_the_default_stderr_sink() throws IOException {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");
    LoggingAgent.openSink(tmp.resolve("trace.ndjson"));
    LoggingAgent.closeSink();

    LoggingAgent.logBranch(0, LOCATION, 58, "IFEQ", 60, 0);

    assertEquals(2, stderrLines().size());
    assertTrue(stderrLines().get(0).startsWith("[J] {"), stderrLines().toString());
  }

  private List<String> stderrLines() {
    String out = captured.toString(StandardCharsets.UTF_8);
    return out.isEmpty() ? List.of() : List.of(out.split("\\R"));
  }
}
