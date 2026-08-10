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

class TracePatternsTest {

  @TempDir Path tmp;

  @Test
  void the_committed_example_config_loads() throws IOException {
    // The docs tell a reader to copy this file. A rule change that invalidates it has to break
    // here rather than in their first run.
    var tp = TracePatterns.fromJson(Path.of("example-patterns.json"));

    assertTrue(tp.matchesClass("com/example/app/Order"));
    assertTrue(tp.matchesOpaqueCall("com/vendor/lib/Widget"));
    assertTrue(tp.matchesOpaqueCall("java/lang/String"));
    assertEquals(List.of("prepareStatement", "executeQuery"), tp.methods());
  }

  // --- matchesClass ---

  @Test
  void matches_class_matching_pattern() {
    var tp = new TracePatterns(List.of(Pattern.compile("com\\.example\\..*")), List.of());
    assertTrue(tp.matchesClass("com/example/MyClass"));
  }

  @Test
  void rejects_class_not_matching_any_pattern() {
    var tp = new TracePatterns(List.of(Pattern.compile("com\\.example\\..*")), List.of());
    assertFalse(tp.matchesClass("org/other/MyClass"));
  }

  @Test
  void any_class_pattern_match_passes() {
    var tp =
        new TracePatterns(
            List.of(
                Pattern.compile("com\\.example\\..*"), Pattern.compile("org\\.other\\..*")),
            List.of());
    assertTrue(tp.matchesClass("org/other/SomeClass"));
  }

  @Test
  void converts_internal_name_slashes_to_dots_for_matching() {
    var tp = new TracePatterns(List.of(Pattern.compile("com\\.example\\.MyClass")), List.of());
    assertTrue(tp.matchesClass("com/example/MyClass"));
  }

  @Test
  void accepts_dot_separated_class_name_directly() {
    var tp = new TracePatterns(List.of(Pattern.compile("com\\.example\\.MyClass")), List.of());
    assertTrue(tp.matchesClass("com.example.MyClass"));
  }

  // --- validation ---

  @Test
  void empty_class_patterns_throws() {
    assertThrows(IllegalArgumentException.class, () -> new TracePatterns(List.of(), List.of()));
  }

  @Test
  void does_not_mutate_input_class_patterns_list() {
    var list = new ArrayList<>(List.of(Pattern.compile("com\\.example\\..*")));
    var tp = new TracePatterns(list, List.of());
    list.clear();
    assertTrue(tp.matchesClass("com/example/Foo"));
  }

  // --- methods ---

  @Test
  void methods_returns_configured_method_names() {
    var tp =
        new TracePatterns(
            List.of(Pattern.compile("com\\.example\\..*")),
            List.of("prepareStatement", "executeQuery"));
    assertEquals(List.of("prepareStatement", "executeQuery"), tp.methods());
  }

  @Test
  void methods_returns_empty_when_not_configured() {
    var tp = new TracePatterns(List.of(Pattern.compile("com\\.example\\..*")), List.of());
    assertTrue(tp.methods().isEmpty());
  }

  // --- fromJson ---

  @Test
  void loads_class_patterns_from_json() throws IOException {
    Path config = tmp.resolve("patterns.json");
    Files.writeString(
        config,
        """
        {
          "class_patterns": [
            "com\\\\.example\\\\..*",
            "org\\\\.other\\\\..*"
          ],
          "opaque_call_patterns": []
        }
        """);
    var tp = TracePatterns.fromJson(config);
    assertTrue(tp.matchesClass("com/example/Foo"));
    assertTrue(tp.matchesClass("org/other/Bar"));
    assertFalse(tp.matchesClass("net/third/Baz"));
  }

  @Test
  void loads_method_patterns_from_json() throws IOException {
    Path config = tmp.resolve("patterns.json");
    Files.writeString(
        config,
        """
        {
          "class_patterns": ["com\\\\.example\\\\..*"],
          "opaque_call_patterns": [],
          "method_patterns": ["prepareStatement", "executeQuery"]
        }
        """);
    var tp = TracePatterns.fromJson(config);
    assertEquals(List.of("prepareStatement", "executeQuery"), tp.methods());
  }

  @Test
  void missing_class_patterns_key_throws() throws IOException {
    Path config = tmp.resolve("bad.json");
    Files.writeString(config, "{\"other\": []}");
    assertThrows(IllegalArgumentException.class, () -> TracePatterns.fromJson(config));
  }

  @Test
  void empty_class_patterns_array_throws() throws IOException {
    Path config = tmp.resolve("bad.json");
    Files.writeString(config, "{\"class_patterns\": []}");
    assertThrows(IllegalArgumentException.class, () -> TracePatterns.fromJson(config));
  }

  @Test
  void empty_method_patterns_array_throws() throws IOException {
    Path config = tmp.resolve("bad.json");
    Files.writeString(
        config, "{\"class_patterns\": [\"com\\\\.example\\\\..*\"], \"method_patterns\": []}");
    assertThrows(IllegalArgumentException.class, () -> TracePatterns.fromJson(config));
  }

  @Test
  void absent_method_patterns_key_returns_empty_methods() throws IOException {
    Path config = tmp.resolve("patterns.json");
    Files.writeString(
        config,
        "{\"class_patterns\": [\"com\\\\.example\\\\..*\"], \"opaque_call_patterns\": []}");
    var tp = TracePatterns.fromJson(config);
    assertTrue(tp.methods().isEmpty());
  }

  // --- opaque_call_patterns ---

  @Test
  void the_key_is_mandatory(@TempDir Path dir) {
    // Probing every call site by default is what pushes a call-heavy method past the 64K limit,
    // so the choice has to be made explicitly rather than defaulted into.
    assertThrows(
        IllegalArgumentException.class,
        () -> write(dir, "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"]}"));
  }

  @Test
  void an_empty_list_still_probes_the_jdk(@TempDir Path dir) throws IOException {
    // The JDK is always opaque: you can never step into it, so a call there is the only record
    // of it happening. An empty list asks for the minimum, not for nothing.
    TracePatterns p =
        write(
            dir,
            "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"],"
                + " \"opaque_call_patterns\": []}");

    assertTrue(p.matchesOpaqueCall("java/lang/String"));
    assertTrue(p.matchesOpaqueCall("javax/sql/DataSource"));
    assertTrue(p.matchesOpaqueCall("jdk/internal/Thing"));
    assertFalse(p.matchesOpaqueCall("com/acme/Thing"));
  }

  @Test
  void configured_patterns_are_added_to_the_jdk_minimum(@TempDir Path dir) throws IOException {
    TracePatterns p =
        write(
            dir,
            "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"],"
                + " \"opaque_call_patterns\": [\"com\\\\.vendor\\\\..*\"]}");

    assertTrue(p.matchesOpaqueCall("com/vendor/lib/Widget"));
    assertTrue(p.matchesOpaqueCall("java/lang/String"));
    assertFalse(p.matchesOpaqueCall("com/acme/Thing"));
  }

  @Test
  void with_the_key_only_matching_owners_are_opaque(@TempDir Path dir) throws IOException {
    TracePatterns p =
        write(
            dir,
            "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"],"
                + " \"opaque_call_patterns\": [\"java\\\\..*\", \"javax\\\\..*\"]}");

    assertTrue(p.matchesOpaqueCall("java/lang/String"));
    assertTrue(p.matchesOpaqueCall("javax/sql/DataSource"));
    assertFalse(p.matchesOpaqueCall("com/acme/Thing"));
    assertFalse(p.matchesOpaqueCall("com/vendor/lib/Widget"));
  }

  @Test
  void an_owner_is_matched_in_dot_notation_like_class_patterns(@TempDir Path dir)
      throws IOException {
    // Bytecode gives slash-separated owners; patterns are written the same way as class_patterns.
    TracePatterns p =
        write(
            dir,
            "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"],"
                + " \"opaque_call_patterns\": [\"java\\\\.lang\\\\.String\"]}");

    assertTrue(p.matchesOpaqueCall("java/lang/String"));
    assertTrue(p.matchesOpaqueCall("java.lang.String"));
  }

  private TracePatterns write(Path dir, String json) throws IOException {
    Path f = dir.resolve("patterns.json");
    Files.writeString(f, json);
    return TracePatterns.fromJson(f);
  }
}
