package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ClassPatternsTest {

  @TempDir Path tmp;

  @Test
  void matches_class_matching_pattern() {
    var cp = new ClassPatterns(List.of(Pattern.compile("com\\.example\\..*")));
    assertTrue(cp.matches("com/example/MyClass"));
  }

  @Test
  void rejects_class_not_matching_any_pattern() {
    var cp = new ClassPatterns(List.of(Pattern.compile("com\\.example\\..*")));
    assertFalse(cp.matches("org/other/MyClass"));
  }

  @Test
  void any_pattern_match_passes() {
    var cp =
        new ClassPatterns(
            List.of(
                Pattern.compile("com\\.example\\..*"), Pattern.compile("org\\.other\\..*")));
    assertTrue(cp.matches("org/other/SomeClass"));
  }

  @Test
  void empty_patterns_matches_nothing() {
    var cp = new ClassPatterns(List.of());
    assertFalse(cp.matches("com/example/MyClass"));
  }

  @Test
  void converts_internal_name_slashes_to_dots_for_matching() {
    var cp = new ClassPatterns(List.of(Pattern.compile("com\\.example\\.MyClass")));
    assertTrue(cp.matches("com/example/MyClass"));
  }

  @Test
  void accepts_dot_separated_name_directly() {
    var cp = new ClassPatterns(List.of(Pattern.compile("com\\.example\\.MyClass")));
    assertTrue(cp.matches("com.example.MyClass"));
  }

  @Test
  void loads_patterns_from_json_file() throws IOException {
    Path config = tmp.resolve("patterns.json");
    // JSON file uses \\ for a literal backslash, so "com\\.example\\..*" in JSON = regex com\.example\..*
    Files.writeString(
        config,
        """
        {
          "patterns": [
            "com\\\\.example\\\\..*",
            "org\\\\.other\\\\..*"
          ]
        }
        """);
    var cp = ClassPatterns.fromJson(config);
    assertTrue(cp.matches("com/example/Foo"));
    assertTrue(cp.matches("org/other/Bar"));
    assertFalse(cp.matches("net/third/Baz"));
  }

  @Test
  void missing_patterns_key_throws() throws IOException {
    Path config = tmp.resolve("bad.json");
    Files.writeString(config, "{\"other\": []}");
    assertThrows(IllegalArgumentException.class, () -> ClassPatterns.fromJson(config));
  }

  @Test
  void empty_array_in_json_loads_no_patterns() throws IOException {
    Path config = tmp.resolve("empty.json");
    Files.writeString(config, "{\"patterns\": []}");
    var cp = ClassPatterns.fromJson(config);
    assertFalse(cp.matches("com/example/Foo"));
  }

  @Test
  void does_not_mutate_input_list() {
    var list = new ArrayList<>(List.of(Pattern.compile("com\\.example\\..*")));
    var cp = new ClassPatterns(list);
    list.clear();
    assertTrue(cp.matches("com/example/Foo"));
  }
}
