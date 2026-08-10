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
          ]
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
    Files.writeString(config, "{\"class_patterns\": [\"com\\\\.example\\\\..*\"]}");
    var tp = TracePatterns.fromJson(config);
    assertTrue(tp.methods().isEmpty());
  }

  // --- opaque_call_patterns ---

  @Test
  void without_the_key_every_call_site_is_opaque(@TempDir Path dir) throws IOException {
    // Backward compatible: an existing config keeps probing every call.
    TracePatterns p = write(dir, "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"]}");

    assertTrue(p.matchesOpaqueCall("java/lang/String"));
    assertTrue(p.matchesOpaqueCall("com/acme/Thing"));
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

  @Test
  void an_empty_list_is_rejected_rather_than_silently_probing_nothing(@TempDir Path dir) {
    // Empty would mean "probe no call at all", which is almost certainly a config mistake;
    // omitting the key is how you ask for everything.
    assertThrows(
        IllegalArgumentException.class,
        () ->
            write(
                dir,
                "{\"class_patterns\": [\"com\\\\.acme\\\\..*\"],"
                    + " \"opaque_call_patterns\": []}"));
  }

  private TracePatterns write(Path dir, String json) throws IOException {
    Path f = dir.resolve("patterns.json");
    Files.writeString(f, json);
    return TracePatterns.fromJson(f);
  }
}
