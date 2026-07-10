package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.bytecode.output.LineMapOutput;

class BytecodeTracerWarClasspathTest {

  private static final Path ORDER_SERVICE =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderService.class").toAbsolutePath();
  private static final Path ORDER_REPOSITORY =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderRepository.class")
          .toAbsolutePath();

  /**
   * Builds a WAR with explicit zip directory entries (WEB-INF/, WEB-INF/classes/, etc.) — SootUp's
   * WarArchiveAnalysisInputLocation.extractWarFile only creates directories for explicit
   * ZipEntry.isDirectory() entries, not implicitly from nested file paths. Real WAR-building tools
   * (e.g. the Maven WAR plugin) always include these; a fixture that omits them fails extraction
   * with NoSuchFileException.
   */
  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      for (String d :
          new String[] {
            "WEB-INF/",
            "WEB-INF/classes/",
            "WEB-INF/classes/com/",
            "WEB-INF/classes/com/example/",
            "WEB-INF/classes/com/example/app/",
            "WEB-INF/lib/"
          }) {
        zos.putNextEntry(new ZipEntry(d));
        zos.closeEntry();
      }

      zos.putNextEntry(new ZipEntry("WEB-INF/classes/com/example/app/OrderService.class"));
      Files.copy(ORDER_SERVICE, zos);
      zos.closeEntry();

      zos.putNextEntry(new ZipEntry("WEB-INF/lib/dep.jar"));
      zos.write(buildDependencyJarBytes());
      zos.closeEntry();
    }
    return warFile;
  }

  private byte[] buildDependencyJarBytes() throws IOException {
    ByteArrayOutputStream jarBytesOut = new ByteArrayOutputStream();
    try (JarOutputStream jos = new JarOutputStream(jarBytesOut)) {
      jos.putNextEntry(new JarEntry("com/example/app/OrderRepository.class"));
      Files.copy(ORDER_REPOSITORY, jos);
      jos.closeEntry();
    }
    return jarBytesOut.toByteArray();
  }

  @Test
  void war_file_as_classpath_entry_resolves_a_packaged_class(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);

    BytecodeTracer tracer =
        new BytecodeTracer(warFile.toString(), List.of("com.example.app"), null);

    LineMapOutput result = tracer.dumpLineMap("com.example.app.OrderService");

    assertEquals("com.example.app.OrderService", result.className());
  }
}
