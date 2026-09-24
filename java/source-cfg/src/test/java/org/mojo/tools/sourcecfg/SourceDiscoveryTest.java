package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class SourceDiscoveryTest {
  @TempDir Path tmp;

  private final SourceDiscovery discovery = new SourceDiscovery();

  private Path touch(String relative) throws IOException {
    Path file = tmp.resolve(relative);
    Files.createDirectories(file.getParent());
    Files.writeString(file, "");
    return file.toAbsolutePath().normalize();
  }

  @Test
  void srcRootsYieldOnlyMainSourcesOfEveryModule() throws IOException {
    Path a = touch("a/src/main/java/x/A.java");
    touch("a/src/test/java/x/ATest.java");
    Path b = touch("b/src/main/java/y/B.java");
    touch("other/Z.java");
    touch("a/src/main/java/x/notes.txt");
    touch("a/src/main/java/module-info.java");

    assertEquals(List.of(a, b), discovery.javaFiles(List.of(), List.of(tmp)));
  }

  @Test
  void srcDirsAreWalkedWholeAndDeduplicatedAgainstRoots() throws IOException {
    Path a = touch("a/src/main/java/x/A.java");
    Path z = touch("other/Z.java");

    assertEquals(
        List.of(a, z),
        discovery.javaFiles(List.of(tmp.resolve("other"), tmp.resolve("a")), List.of(tmp)));
  }

  @Test
  void classpathCombinesStringsAndJarDirectories() throws IOException {
    Path j1 = touch("lib/one.jar");
    Path j2 = touch("lib/nested/two.jar");
    touch("lib/readme.txt");

    assertEquals(
        List.of("/x/a.jar", "/x/classes", j2.toString(), j1.toString()),
        discovery.classpathEntries(
            List.of("/x/a.jar" + File.pathSeparator + File.pathSeparator + "/x/classes"),
            List.of(tmp.resolve("lib"))));
  }
}
