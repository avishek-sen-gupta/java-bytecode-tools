package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import sootup.java.core.JavaIdentifierFactory;
import sootup.java.core.JavaSootClass;
import sootup.java.core.types.JavaClassType;

/**
 * A classpath entry holding no class under any {@code --prefix} is registered as a library.
 *
 * <p>What rides on the flag is the amount of work done, not the answer: SootUp's CHA worklist skips
 * any method whose declaring class {@code isLibraryClass()}, so an entry left at {@code
 * Application} has every body in it converted and walked before {@code buildcg} filters it back
 * out. On a classpath with an application server on it that is nearly all of the work — and it is
 * where the failures are, since one unconvertible library body aborts the whole graph.
 *
 * <p>The classification is INFERRED from the entry's contents rather than declared, so these tests
 * pin the inference: what it does to a jar, to a directory, to an entry holding both project and
 * non-project code, and what it does when the caller gave no prefixes at all.
 */
class BytecodeTracerLibraryScopeTest {

  private static final String PROJECT_PREFIX = "com.example.app";
  private static final Path FIXTURE_CLASSES =
      Paths.get("../../test-fixtures/classes").toAbsolutePath();
  private static final String PROJECT_CLASS = "com.example.app.OrderService";
  private static final String LIBRARY_CLASS = "com.example.thirdparty.Helper";

  /**
   * Pinned, and must be: SootUp's ASM reads no class file newer than Java 21 (major 65), and on a
   * newer toolchain a bare {@code javac} emits something it cannot read. SootUp does not fail on
   * that — it logs a WARN and silently skips the class, so the fixture would simply be absent from
   * the view and every assertion here would fail as "not on the classpath at all".
   */
  private static final String FIXTURE_RELEASE = "21";

  @TempDir Path tmp;

  private static JavaClassType type(String fqcn) {
    return JavaIdentifierFactory.getInstance().getClassType(fqcn);
  }

  /** Compiles a class outside the project prefix; nothing in the fixtures is outside it. */
  private Path compileLibraryClassInto(Path outDir) throws Exception {
    Path src = Files.createDirectories(tmp.resolve("src")).resolve("Helper.java");
    Files.writeString(
        src,
        """
        package com.example.thirdparty;

        public class Helper {
          public int help() {
            return 1;
          }
        }
        """);
    Files.createDirectories(outDir);
    int rc =
        javax.tools.ToolProvider.getSystemJavaCompiler()
            .run(
                null,
                null,
                null,
                "--release",
                FIXTURE_RELEASE,
                "-d",
                outDir.toString(),
                src.toString());
    assertEquals(0, rc, "fixture compilation must succeed");
    return outDir;
  }

  private Path jarOf(Path classesDir, String jarName) throws Exception {
    Path jar = tmp.resolve(jarName);
    try (JarOutputStream jos = new JarOutputStream(Files.newOutputStream(jar))) {
      try (var walk = Files.walk(classesDir)) {
        for (Path f : walk.filter(p -> p.toString().endsWith(".class")).toList()) {
          jos.putNextEntry(new JarEntry(classesDir.relativize(f).toString().replace('\\', '/')));
          Files.copy(f, jos);
          jos.closeEntry();
        }
      }
    }
    return jar;
  }

  private BytecodeTracer tracer(String classpath, List<String> prefixes) {
    return new BytecodeTracer(classpath, prefixes, null);
  }

  private JavaSootClass resolve(BytecodeTracer tracer, String fqcn) {
    return tracer
        .getView()
        .getClass(type(fqcn))
        .orElseThrow(() -> new AssertionError("not on the classpath at all: " + fqcn));
  }

  @Test
  void aJarWithNoProjectClassInItIsALibrary() throws Exception {
    Path libJar = jarOf(compileLibraryClassInto(tmp.resolve("libclasses")), "third-party.jar");
    BytecodeTracer tracer = tracer(FIXTURE_CLASSES + ":" + libJar, List.of(PROJECT_PREFIX));

    assertTrue(
        resolve(tracer, LIBRARY_CLASS).isLibraryClass(), "jar holds no com.example.app class");
    assertTrue(
        resolve(tracer, PROJECT_CLASS).isApplicationClass(),
        "and the project entry must be unaffected");
  }

  @Test
  void aDirectoryWithNoProjectClassInItIsALibrary() throws Exception {
    Path libDir = compileLibraryClassInto(tmp.resolve("libdir"));
    BytecodeTracer tracer = tracer(FIXTURE_CLASSES + ":" + libDir, List.of(PROJECT_PREFIX));

    assertTrue(
        resolve(tracer, LIBRARY_CLASS).isLibraryClass(),
        "a directory entry is classified the same way a jar is");
  }

  @Test
  void anEntryHoldingBothProjectAndOtherCodeStaysApplication() throws Exception {
    // One class under the prefix is enough: the entry can contribute project code, and the flag is
    // per entry, so everything else in it has to come along.
    Path mixed = compileLibraryClassInto(tmp.resolve("mixed"));
    Path pkg = Files.createDirectories(mixed.resolve("com/example/app"));
    Files.copy(
        FIXTURE_CLASSES.resolve("com/example/app/OrderService.class"),
        pkg.resolve("OrderService.class"));

    BytecodeTracer tracer = tracer(mixed.toString(), List.of(PROJECT_PREFIX));

    assertTrue(resolve(tracer, PROJECT_CLASS).isApplicationClass());
    assertTrue(
        resolve(tracer, LIBRARY_CLASS).isApplicationClass(),
        "cannot be split: the source type belongs to the entry, not to the class");
  }

  @Test
  void withoutPrefixesEveryEntryStaysApplication() throws Exception {
    Path libJar = jarOf(compileLibraryClassInto(tmp.resolve("libclasses2")), "no-prefix.jar");
    BytecodeTracer tracer = tracer(FIXTURE_CLASSES + ":" + libJar, List.of());

    assertTrue(
        resolve(tracer, LIBRARY_CLASS).isApplicationClass(),
        "no prefixes means the caller has declared the whole classpath to be the project");
  }

  @Test
  void aLibraryClassIsStillResolvableAndStillHasItsBody() throws Exception {
    // Library is a scope flag, not a redaction: the analysis still needs to read these classes to
    // resolve a call INTO them. Only the walking out of them stops.
    Path libJar = jarOf(compileLibraryClassInto(tmp.resolve("libclasses3")), "readable.jar");
    BytecodeTracer tracer = tracer(FIXTURE_CLASSES + ":" + libJar, List.of(PROJECT_PREFIX));

    JavaSootClass helper = resolve(tracer, LIBRARY_CLASS);
    assertTrue(
        helper.getMethods().stream().anyMatch(m -> m.getName().equals("help") && m.hasBody()),
        "a library class keeps its methods and their bodies");
  }
}
