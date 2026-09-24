package org.mojo.tools.sourcecfg;

import java.io.File;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.stream.Stream;

/** Turns CLI source and classpath options into concrete files and classpath entries. */
public final class SourceDiscovery {
  private static final Path MAIN_JAVA = Path.of("src", "main", "java");
  private static final String JAVA_SUFFIX = ".java";
  private static final String JAR_SUFFIX = ".jar";

  /** Compilation is classpath-mode; several module declarations cannot share one javac run. */
  private static final String MODULE_INFO = "module-info.java";

  public List<Path> javaFiles(List<Path> srcDirs, List<Path> srcRoots) {
    Stream<Path> dirs =
        Stream.concat(srcDirs.stream(), srcRoots.stream().flatMap(this::mainJavaDirsUnder));
    return dirs.flatMap(dir -> filesEndingWith(dir, JAVA_SUFFIX))
        .filter(p -> !p.getFileName().toString().equals(MODULE_INFO))
        .map(p -> p.toAbsolutePath().normalize())
        .distinct()
        .sorted()
        .toList();
  }

  public List<String> classpathEntries(List<String> classpaths, List<Path> jarDirs) {
    Stream<String> given =
        classpaths.stream()
            .flatMap(cp -> Arrays.stream(cp.split(File.pathSeparator)))
            .filter(entry -> !entry.isEmpty());
    Stream<String> jars =
        jarDirs.stream()
            .flatMap(dir -> filesEndingWith(dir, JAR_SUFFIX).sorted())
            .map(p -> p.toAbsolutePath().normalize().toString());
    return Stream.concat(given, jars).toList();
  }

  private Stream<Path> mainJavaDirsUnder(Path root) {
    return walk(root).filter(Files::isDirectory).filter(p -> p.endsWith(MAIN_JAVA));
  }

  private Stream<Path> filesEndingWith(Path dir, String suffix) {
    return walk(dir).filter(Files::isRegularFile).filter(p -> p.toString().endsWith(suffix));
  }

  private Stream<Path> walk(Path dir) {
    try (Stream<Path> paths = Files.walk(dir)) {
      return paths.toList().stream();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
