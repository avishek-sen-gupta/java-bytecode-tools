package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;

class ClasspathExpanderTest {

  private final ClasspathExpander expander = new ClasspathExpander();

  @Test
  void warEntries_returns_classes_dir_and_lib_wildcard() {
    Path root = Paths.get("/fake/extracted");

    List<String> entries = expander.warEntries(root);

    assertEquals(
        List.of(
            Paths.get("/fake/extracted/WEB-INF/classes").toString(),
            Paths.get("/fake/extracted/WEB-INF/lib/*").toString()),
        entries);
  }

  @Test
  void warEntries_returns_unmodifiable_list() {
    List<String> entries = expander.warEntries(Paths.get("/fake/extracted"));

    assertThrows(UnsupportedOperationException.class, () -> entries.add("extra"));
  }

  @Test
  void warEntries_resolves_relative_to_given_root_not_cwd() {
    Path root = Paths.get("some/relative/root");

    List<String> entries = expander.warEntries(root);

    assertEquals(root.resolve("WEB-INF/classes").toString(), entries.get(0));
    assertEquals(root.resolve("WEB-INF/lib/*").toString(), entries.get(1));
  }
}
