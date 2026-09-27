package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ClassFileIndexTest {

  /** A class file only has to be distinguishable here, not loadable. */
  private static final byte[] FROM_DIRECTORY = {(byte) 0xCA, (byte) 0xFE, 1};

  private static final byte[] FROM_JAR = {(byte) 0xCA, (byte) 0xFE, 2};

  private Path classInDirectory(Path dir, String binaryName, byte[] bytes) throws IOException {
    Path file = dir.resolve(binaryName.replace('.', '/') + ".class");
    Files.createDirectories(file.getParent());
    Files.write(file, bytes);
    return dir;
  }

  private Path jarContaining(Path dir, String name, String binaryName, byte[] bytes)
      throws IOException {
    Path jar = dir.resolve(name);
    try (OutputStream out = Files.newOutputStream(jar);
        JarOutputStream jos = new JarOutputStream(out)) {
      jos.putNextEntry(new JarEntry("META-INF/"));
      jos.closeEntry();
      jos.putNextEntry(new JarEntry("config.properties"));
      jos.write("k=v".getBytes());
      jos.closeEntry();
      jos.putNextEntry(new JarEntry(binaryName.replace('.', '/') + ".class"));
      jos.write(bytes);
      jos.closeEntry();
    }
    return jar;
  }

  @Test
  void findsAClassInADirectory(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      assertArrayEquals(FROM_DIRECTORY, index.bytesFor("com.example.Foo"));
      assertTrue(index.contains("com.example.Foo"));
    }
  }

  @Test
  void findsAClassInAJar(@TempDir Path tmp) throws IOException {
    Path jar = jarContaining(tmp, "lib.jar", "com.example.Bar", FROM_JAR);
    try (ClassFileIndex index = ClassFileIndex.over(jar.toString())) {
      assertArrayEquals(FROM_JAR, index.bytesFor("com.example.Bar"));
    }
  }

  @Test
  void anAbsentClassYieldsNoBytesRatherThanNull(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      assertEquals(0, index.bytesFor("com.example.Absent").length);
      assertFalse(index.contains("com.example.Absent"));
    }
  }

  // Review Focus #2
  @Test
  void classpathOrderDecidesWhenTwoEntriesHoldTheSameClass(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Dup", FROM_DIRECTORY);
    Path jar = jarContaining(tmp, "dup.jar", "com.example.Dup", FROM_JAR);
    try (ClassFileIndex first = ClassFileIndex.over(dir + ":" + jar)) {
      assertArrayEquals(FROM_DIRECTORY, first.bytesFor("com.example.Dup"));
    }
    try (ClassFileIndex first = ClassFileIndex.over(jar + ":" + dir)) {
      assertArrayEquals(FROM_JAR, first.bytesFor("com.example.Dup"));
    }
  }

  // Review Focus #1. Asking for "META-INF" proved nothing, because bytesFor appends .class and so
  // looked up a name the jar never had. A directory entry that WOULD collide is the real case.
  @Test
  void aJarsDirectoriesAndResourcesAreIgnored(@TempDir Path tmp) throws IOException {
    Path jar = tmp.resolve("lib.jar");
    try (OutputStream out = Files.newOutputStream(jar);
        JarOutputStream jos = new JarOutputStream(out)) {
      jos.putNextEntry(new JarEntry("com/example/Collides.class/"));
      jos.closeEntry();
      jos.putNextEntry(new JarEntry("config.properties"));
      jos.write("k=v".getBytes());
      jos.closeEntry();
      jos.putNextEntry(new JarEntry("com/example/Bar.class"));
      jos.write(FROM_JAR);
      jos.closeEntry();
    }
    try (ClassFileIndex index = ClassFileIndex.over(jar.toString())) {
      assertEquals(
          0,
          index.bytesFor("com.example.Collides").length,
          "a directory entry whose name matches the resource must not answer as a class");
      assertArrayEquals(FROM_JAR, index.bytesFor("com.example.Bar"));
    }
  }

  @Test
  void aClasspathEntryThatDoesNotExistIsSkipped(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over("/no/such/place:" + dir + ":")) {
      assertArrayEquals(FROM_DIRECTORY, index.bytesFor("com.example.Foo"));
    }
  }

  @Test
  void aClasspathEntryThatIsNotAJarIsSkipped(@TempDir Path tmp) throws IOException {
    // A WEB-INF classpath routinely carries a README or a truncated jar. buildBeanLoader always
    // tolerated those because URLClassLoader resolves lazily; refusing them here would turn a run
    // that used to work into no output at all.
    Path notes = tmp.resolve("notes.txt");
    Files.writeString(notes, "not a jar");
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over(notes + ":" + dir)) {
      assertArrayEquals(FROM_DIRECTORY, index.bytesFor("com.example.Foo"));
    }
  }

  @Test
  void anEmptyClasspathFindsNothingRatherThanFailing() throws IOException {
    try (ClassFileIndex index = ClassFileIndex.over("")) {
      assertEquals(0, index.bytesFor("com.example.Foo").length);
    }
  }
}
