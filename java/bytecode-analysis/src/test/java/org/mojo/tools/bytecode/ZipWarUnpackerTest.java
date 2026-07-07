package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ZipWarUnpackerTest {

  private final ZipWarUnpacker unpacker = new ZipWarUnpacker();

  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      writeEntry(zos, "WEB-INF/classes/com/example/app/Foo.class", "FAKE_CLASS_BYTES");
      writeEntry(zos, "WEB-INF/lib/dep.jar", "FAKE_JAR_BYTES");
      writeEntry(zos, "WEB-INF/web.xml", "<web-app/>");
    }
    return warFile;
  }

  private void writeEntry(ZipOutputStream zos, String name, String content) throws IOException {
    zos.putNextEntry(new ZipEntry(name));
    zos.write(content.getBytes(StandardCharsets.UTF_8));
    zos.closeEntry();
  }

  @Test
  void unpack_extracts_classes_directory_with_matching_content(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    unpacker.unpack(warFile, targetDir);

    Path classFile = targetDir.resolve("WEB-INF/classes/com/example/app/Foo.class");
    assertTrue(Files.exists(classFile), "expected " + classFile + " to exist");
    assertEquals("FAKE_CLASS_BYTES", Files.readString(classFile));
  }

  @Test
  void unpack_extracts_lib_jar_with_matching_content(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    unpacker.unpack(warFile, targetDir);

    Path jarFile = targetDir.resolve("WEB-INF/lib/dep.jar");
    assertTrue(Files.exists(jarFile), "expected " + jarFile + " to exist");
    assertEquals("FAKE_JAR_BYTES", Files.readString(jarFile));
  }

  @Test
  void unpack_returns_the_target_directory(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    Path result = unpacker.unpack(warFile, targetDir);

    assertEquals(targetDir, result);
  }
}
