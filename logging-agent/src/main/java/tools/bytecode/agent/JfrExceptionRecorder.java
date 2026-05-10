package tools.bytecode.agent;

import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import jdk.jfr.Recording;
import jdk.jfr.consumer.RecordedClass;
import jdk.jfr.consumer.RecordedEvent;
import jdk.jfr.consumer.RecordedFrame;
import jdk.jfr.consumer.RecordedStackTrace;
import jdk.jfr.consumer.RecordingFile;

/**
 * Starts a JFR recording scoped to jdk.JavaExceptionThrow events, then on shutdown writes a JSON
 * file of all thrown exceptions whose top stack frame matches the configured class prefixes.
 *
 * <p>Usage:
 *
 * <pre>
 *   JfrExceptionRecorder.start(jfrPath, jsonPath, prefixes);
 *   // ... run code ...
 *   JfrExceptionRecorder.stopAndWrite();
 * </pre>
 */
public class JfrExceptionRecorder {

  private static final String JFR_EVENT_EXCEPTION = "jdk.JavaExceptionThrow";
  private static final String JFR_EVENT_ERROR = "jdk.JavaErrorThrow";

  private static Recording recording;
  private static Path jfrOutput;
  private static Path jsonOutput;
  private static String[] classPrefixes;

  public static void start(Path jfrFile, Path jsonFile, String[] prefixes) throws IOException {
    jfrOutput = jfrFile;
    jsonOutput = jsonFile;
    classPrefixes = prefixes;

    recording = new Recording();
    recording.enable(JFR_EVENT_EXCEPTION).withStackTrace();
    recording.enable(JFR_EVENT_ERROR).withStackTrace();
    recording.setDestination(jfrFile);
    recording.start();
  }

  public static void stopAndWrite() throws IOException {
    if (recording == null) return;
    recording.stop();
    recording.close();
    recording = null;

    List<RecordedEvent> events = readMatchingEvents(jfrOutput, classPrefixes);
    writeJson(events, jsonOutput);
  }

  private static List<RecordedEvent> readMatchingEvents(Path jfrFile, String[] prefixes)
      throws IOException {
    // Convert slash-separated agent prefixes (com/example) to dot-separated (com.example)
    String[] dotPrefixes =
        Arrays.stream(prefixes).map(p -> p.replace('/', '.')).toArray(String[]::new);

    List<RecordedEvent> matched = new ArrayList<>();
    try (RecordingFile rf = new RecordingFile(jfrFile)) {
      while (rf.hasMoreEvents()) {
        RecordedEvent event = rf.readEvent();
        String name = event.getEventType().getName();
        if (!name.equals(JFR_EVENT_EXCEPTION) && !name.equals(JFR_EVENT_ERROR)) continue;
        if (matchesPrefix(event, dotPrefixes)) matched.add(event);
      }
    }
    return matched;
  }

  private static boolean matchesPrefix(RecordedEvent event, String[] dotPrefixes) {
    RecordedStackTrace stackTrace = event.getStackTrace();
    if (stackTrace == null) return false;
    for (RecordedFrame frame : stackTrace.getFrames()) {
      String cls = frame.getMethod().getType().getName().replace('/', '.');
      for (String prefix : dotPrefixes) {
        if (cls.startsWith(prefix)) return true;
      }
    }
    return false;
  }

  private static void writeJson(List<RecordedEvent> events, Path jsonFile) throws IOException {
    if (events.isEmpty()) {
      java.nio.file.Files.writeString(jsonFile, "[]");
      return;
    }
    StringBuilder sb = new StringBuilder();
    sb.append("[\n");
    for (int i = 0; i < events.size(); i++) {
      sb.append(eventToJson(events.get(i)));
      if (i < events.size() - 1) sb.append(",");
      sb.append("\n");
    }
    sb.append("]");
    java.nio.file.Files.writeString(jsonFile, sb.toString());
  }

  private static String eventToJson(RecordedEvent event) {
    RecordedClass thrownClass = event.getValue("thrownClass");
    String type = thrownClass != null ? thrownClass.getName().replace('/', '.') : "unknown";
    String message = event.getValue("message");
    if (message == null) message = "";

    StringBuilder sb = new StringBuilder();
    sb.append("  {\n");
    sb.append("    \"type\": ").append(jsonString(type)).append(",\n");
    sb.append("    \"message\": ").append(jsonString(message)).append(",\n");
    sb.append("    \"stackTrace\": ").append(stackTraceToJson(event.getStackTrace()));
    sb.append("\n  }");
    return sb.toString();
  }

  private static String stackTraceToJson(RecordedStackTrace stackTrace) {
    if (stackTrace == null) return "[]";
    List<RecordedFrame> frames = stackTrace.getFrames();
    StringBuilder sb = new StringBuilder();
    sb.append("[\n");
    for (int i = 0; i < frames.size(); i++) {
      RecordedFrame frame = frames.get(i);
      String cls = frame.getMethod().getType().getName().replace('/', '.');
      String method = frame.getMethod().getName();
      int line = frame.getLineNumber();
      sb.append("      {\"class\": ")
          .append(jsonString(cls))
          .append(", \"method\": ")
          .append(jsonString(method))
          .append(", \"line\": ")
          .append(line)
          .append("}");
      if (i < frames.size() - 1) sb.append(",");
      sb.append("\n");
    }
    sb.append("    ]");
    return sb.toString();
  }

  private static String jsonString(String s) {
    if (s == null) return "null";
    return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n") + "\"";
  }
}
