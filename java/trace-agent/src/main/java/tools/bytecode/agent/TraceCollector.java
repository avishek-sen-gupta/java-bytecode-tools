package tools.bytecode.agent;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Static trace store. Collects (classId, line) probe hits; flushes to JSON on demand. */
public final class TraceCollector {

  private static String[] classIdToName = new String[0];
  private static Path outputPath;
  private static final List<int[]> trace = Collections.synchronizedList(new ArrayList<>());

  public static void init(String[] names, Path output) {
    classIdToName = names;
    outputPath = output;
  }

  public static void record(int classId, int line) {
    trace.add(new int[] {classId, line});
  }

  public static List<int[]> getTrace() {
    return List.copyOf(trace);
  }

  public static void reset() {
    trace.clear();
    classIdToName = new String[0];
    outputPath = null;
  }

  public static void flush() {
    if (outputPath == null) return;
    synchronized (trace) {
      StringBuilder sb = new StringBuilder("[");
      for (int i = 0; i < trace.size(); i++) {
        int[] entry = trace.get(i);
        if (i > 0) sb.append(",");
        sb.append("\n  {\"class\":\"")
            .append(classIdToName[entry[0]])
            .append("\",\"line\":")
            .append(entry[1])
            .append("}");
      }
      sb.append("\n]");
      try {
        if (outputPath.getParent() != null) {
          Files.createDirectories(outputPath.getParent());
        }
        Files.writeString(outputPath, sb.toString());
      } catch (IOException e) {
        System.err.println("[trace-agent] Failed to write trace: " + e.getMessage());
      }
    }
  }
}
