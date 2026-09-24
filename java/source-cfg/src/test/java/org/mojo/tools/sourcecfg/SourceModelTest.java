package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import javax.tools.ToolProvider;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class SourceModelTest {
  @TempDir Path tmp;

  private final SourceModel model = new SourceModel(ToolProvider.getSystemJavaCompiler());

  private Path write(String relative, String content) throws IOException {
    Path file = tmp.resolve(relative);
    Files.createDirectories(file.getParent());
    Files.writeString(file, content);
    return file;
  }

  @Test
  void attributesAFixtureWithoutErrors() {
    AttributedSources sources = new FixtureCompiler().compile("basic");

    assertEquals(1, sources.units().size());
    assertEquals(List.of(), sources.errors());
    assertEquals("demo.Basic", sources.elements().getTypeElement("demo.Basic").toString());
  }

  @Test
  void reportsUnresolvedSymbolsAsErrors() throws IOException {
    Path file =
        write("src/demo/Broken.java", "package demo; class Broken { void f() { missing(); } }");

    AttributedSources sources = model.compile(List.of(file), List.of(), StandardCharsets.UTF_8);

    assertEquals(1, sources.errors().size());
    assertTrue(sources.errors().get(0).contains("cannot find symbol"), sources.errors().get(0));
    assertTrue(sources.errors().get(0).contains("Broken.java:1"), sources.errors().get(0));
  }

  @Test
  void resolvesTypesFromTheClasspathWithoutTheirSource() throws IOException {
    Path lib =
        write(
            "lib/lib/Helper.java",
            "package lib; public class Helper { public static int one() { return 1; } }");
    Path classes = tmp.resolve("classes");
    int javac =
        ToolProvider.getSystemJavaCompiler()
            .run(null, null, null, "-d", classes.toString(), lib.toString());
    assertEquals(0, javac);
    Path user =
        write(
            "src/demo/User.java",
            "package demo; class User { int f() { return lib.Helper.one(); } }");

    AttributedSources withCp =
        model.compile(List.of(user), List.of(classes.toString()), StandardCharsets.UTF_8);
    AttributedSources withoutCp = model.compile(List.of(user), List.of(), StandardCharsets.UTF_8);

    assertEquals(List.of(), withCp.errors());
    assertEquals(1, withoutCp.errors().size());
  }
}
