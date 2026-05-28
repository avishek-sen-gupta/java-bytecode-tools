package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TraceCollectorTest {

  @BeforeEach
  void reset() {
    TraceCollector.reset();
  }

  @Test
  void record_appendsEntry() {
    TraceCollector.init(new String[] {"com.example.Foo"}, null);
    TraceCollector.record(0, 42);

    var trace = TraceCollector.getTrace();
    assertEquals(1, trace.size());
    assertArrayEquals(new int[] {0, 42}, trace.get(0));
  }

  @Test
  void reset_clearsTrace() {
    TraceCollector.init(new String[] {"com.example.Foo"}, null);
    TraceCollector.record(0, 10);
    TraceCollector.reset();

    assertTrue(TraceCollector.getTrace().isEmpty());
  }

  @Test
  void flush_writesJsonArray(@TempDir Path tmp) throws Exception {
    Path out = tmp.resolve("trace.json");
    TraceCollector.init(new String[] {"com.example.Foo", "com.example.Bar"}, out);
    TraceCollector.record(0, 10);
    TraceCollector.record(1, 42);
    TraceCollector.flush();

    String content = Files.readString(out);
    assertTrue(content.contains("\"class\":\"com.example.Foo\""));
    assertTrue(content.contains("\"line\":10"));
    assertTrue(content.contains("\"class\":\"com.example.Bar\""));
    assertTrue(content.contains("\"line\":42"));
    // Foo entry comes before Bar entry in the output
    assertTrue(content.indexOf("com.example.Foo") < content.indexOf("com.example.Bar"));
  }

  @Test
  void flush_withNullOutput_doesNotThrow() {
    TraceCollector.init(new String[] {"com.example.Foo"}, null);
    TraceCollector.record(0, 10);
    assertDoesNotThrow(TraceCollector::flush);
  }
}
