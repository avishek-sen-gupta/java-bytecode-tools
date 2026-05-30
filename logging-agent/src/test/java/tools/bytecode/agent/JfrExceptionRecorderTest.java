package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class JfrExceptionRecorderTest {

  @TempDir Path tmp;

  @Test
  void writesJsonFileWithThrownException() throws Exception {
    Path jfrFile = tmp.resolve("test.jfr");
    Path jsonFile = tmp.resolve("test.json");

    JfrExceptionRecorder.start(jfrFile, jsonFile, new TracePatterns(List.of(Pattern.compile("tools\\.bytecode\\.agent\\..*")), List.of()));
    try {
      throwForTest();
    } catch (RuntimeException ignored) {
    }
    JfrExceptionRecorder.stopAndWrite();

    assertTrue(Files.exists(jsonFile), "JSON output file should exist");
    String json = Files.readString(jsonFile);
    assertTrue(json.contains("RuntimeException"), "should contain exception type");
    assertTrue(json.contains("throwForTest"), "should contain method name in stack trace");
  }

  @Test
  void emptyJsonArrayWhenNoMatchingEvents() throws Exception {
    Path jfrFile = tmp.resolve("empty.jfr");
    Path jsonFile = tmp.resolve("empty.json");

    // pattern that won't match anything thrown in this test
    JfrExceptionRecorder.start(jfrFile, jsonFile, new TracePatterns(List.of(Pattern.compile("com\\.no\\.such\\.package\\..*")), List.of()));
    JfrExceptionRecorder.stopAndWrite();

    assertTrue(Files.exists(jsonFile), "JSON output file should exist even when empty");
    String json = Files.readString(jsonFile).trim();
    assertEquals("[]", json, "should be empty JSON array");
  }

  @Test
  void jsonStructureIsCorrect() throws Exception {
    Path jfrFile = tmp.resolve("struct.jfr");
    Path jsonFile = tmp.resolve("struct.json");

    JfrExceptionRecorder.start(jfrFile, jsonFile, new TracePatterns(List.of(Pattern.compile("tools\\.bytecode\\.agent\\..*")), List.of()));
    try {
      throwForTest();
    } catch (RuntimeException ignored) {
    }
    JfrExceptionRecorder.stopAndWrite();

    String json = Files.readString(jsonFile);
    assertTrue(json.startsWith("["), "JSON should be an array");
    assertTrue(json.contains("\"type\""), "event should have type field");
    assertTrue(json.contains("\"stackTrace\""), "event should have stackTrace field");
    assertTrue(json.contains("\"class\""), "stack frame should have class field");
    assertTrue(json.contains("\"method\""), "stack frame should have method field");
    assertTrue(json.contains("\"line\""), "stack frame should have line field");
  }

  private void throwForTest() {
    throw new RuntimeException("test exception from JFR recorder test");
  }
}
