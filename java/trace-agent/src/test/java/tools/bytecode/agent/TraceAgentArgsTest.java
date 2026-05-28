package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TraceAgentArgsTest {

  @Test
  void parseArgs_extractsKeyValuePairs() {
    Map<String, String> args =
        TraceAgent.parseArgs("path=/tmp/p.json,path_index=1,output=/tmp/t.json");
    assertEquals("/tmp/p.json", args.get("path"));
    assertEquals("1", args.get("path_index"));
    assertEquals("/tmp/t.json", args.get("output"));
  }

  @Test
  void parseArgs_returnsEmptyMap_forNull() {
    assertTrue(TraceAgent.parseArgs(null).isEmpty());
  }

  @Test
  void parseArgs_returnsEmptyMap_forBlank() {
    assertTrue(TraceAgent.parseArgs("   ").isEmpty());
  }

  @Test
  void extractPath_returnsStepsAtIndex(@TempDir Path tmp) throws Exception {
    // Write a path JSON with two paths
    String json =
        "[["
            + "{\"line\":10,\"class\":\"com.example.Foo\",\"source\":\"x = 1\"},"
            + "{\"line\":15,\"class\":\"com.example.Bar\",\"source\":\"y = 2\"}"
            + "],["
            + "{\"line\":20,\"class\":\"com.example.Baz\",\"source\":\"z = 3\"}"
            + "]]";
    Path pathFile = tmp.resolve("paths.json");
    Files.writeString(pathFile, json);

    List<Map<String, Object>> path = TraceAgent.loadPath(pathFile.toString(), 0);
    assertEquals(2, path.size());
    assertEquals(10, path.get(0).get("line"));
    assertEquals("com.example.Foo", path.get(0).get("class"));
  }

  @Test
  void extractClassWhitelist_returnsUniqueInternalNames(@TempDir Path tmp) throws Exception {
    String json =
        "[["
            + "{\"line\":10,\"class\":\"com.example.Foo\",\"source\":\"\"},"
            + "{\"line\":15,\"class\":\"com.example.Foo\",\"source\":\"\"},"
            + "{\"line\":20,\"class\":\"com.example.Bar\",\"source\":\"\"}"
            + "]]";
    Path pathFile = tmp.resolve("paths.json");
    Files.writeString(pathFile, json);

    List<Map<String, Object>> path = TraceAgent.loadPath(pathFile.toString(), 0);
    Map<String, Integer> whitelist = TraceAgent.buildClassIdMap(path);

    // Two distinct classes
    assertEquals(2, whitelist.size());
    // Internal name format (slashes)
    assertTrue(whitelist.containsKey("com/example/Foo"));
    assertTrue(whitelist.containsKey("com/example/Bar"));
    // Different IDs
    assertNotEquals(whitelist.get("com/example/Foo"), whitelist.get("com/example/Bar"));
  }
}
