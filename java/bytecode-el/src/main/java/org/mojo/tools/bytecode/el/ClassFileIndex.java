package org.mojo.tools.bytecode.el;

import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;

/**
 * Maps a binary class name to the bytes of its class file, across the directories and jars of an
 * application classpath.
 *
 * <p>This is the only code here that opens a jar, and it knows nothing about EL, beans or types: it
 * answers one question, so that reading a class file can be tested without a bean in sight.
 */
public final class ClassFileIndex implements Closeable {

  private static final byte[] ABSENT = new byte[0];
  private static final String CLASS_SUFFIX = ".class";
  private static final String ENTRY_SEPARATOR = ":";

  /**
   * One classpath entry. Directories and jars are held in a single ordered list rather than one
   * list each, because a class present in both must resolve to whichever the classpath names first
   * — the rule the JVM itself applies.
   */
  private interface Source extends Closeable {
    byte[] bytesFor(String resource);
  }

  private record Directory(Path root) implements Source {
    @Override
    public byte[] bytesFor(String resource) {
      Path candidate = root.resolve(resource);
      if (!Files.isRegularFile(candidate)) return ABSENT;
      try {
        return Files.readAllBytes(candidate);
      } catch (IOException e) {
        return ABSENT;
      }
    }

    @Override
    public void close() {}
  }

  private record Archive(JarFile jar) implements Source {
    @Override
    public byte[] bytesFor(String resource) {
      JarEntry entry = jar.getJarEntry(resource);
      // No isDirectory() check: getJarEntry resolves a colliding directory entry, and a directory
      // has no content, so it already yields no bytes. A guard that cannot change an answer is one
      // nothing can test.
      if (entry == null) return ABSENT;
      try (InputStream in = jar.getInputStream(entry)) {
        return in.readAllBytes();
      } catch (IOException e) {
        return ABSENT;
      }
    }

    @Override
    public void close() throws IOException {
      jar.close();
    }
  }

  private final List<Source> sources;

  private ClassFileIndex(List<Source> sources) {
    this.sources = sources;
  }

  /** Entries are colon-separated, in the order the JVM would search them. */
  public static ClassFileIndex over(String classpath) throws IOException {
    List<Source> sources = new ArrayList<>();
    for (String entry : classpath.split(ENTRY_SEPARATOR)) {
      if (entry.isBlank()) continue;
      Path path = Path.of(entry);
      if (Files.isDirectory(path)) {
        sources.add(new Directory(path));
      } else if (Files.isRegularFile(path)) {
        // A WEB-INF classpath routinely carries a README or a truncated jar, and the classloader
        // this replaces tolerated both because it resolves lazily. Refusing them here would turn a
        // run that used to work into no output at all.
        try {
          sources.add(new Archive(new JarFile(path.toFile())));
        } catch (IOException notAJar) {
          continue;
        }
      }
    }
    return new ClassFileIndex(sources);
  }

  /** The class file's bytes, or a zero-length array when this classpath does not hold it. */
  public byte[] bytesFor(String binaryName) {
    String resource = binaryName.replace('.', '/') + CLASS_SUFFIX;
    for (Source source : sources) {
      byte[] bytes = source.bytesFor(resource);
      if (bytes.length > 0) return bytes;
    }
    return ABSENT;
  }

  public boolean contains(String binaryName) {
    return bytesFor(binaryName).length > 0;
  }

  @Override
  public void close() {
    for (Source source : sources) {
      try {
        source.close();
      } catch (IOException ignored) {
        // A jar that will not close cannot make the run's answers wrong.
      }
    }
  }
}
