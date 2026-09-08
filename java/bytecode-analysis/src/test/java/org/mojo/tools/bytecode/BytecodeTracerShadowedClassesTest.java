package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import sootup.java.core.JavaIdentifierFactory;
import sootup.java.core.JavaSootClass;

/**
 * The same fully-qualified name on two classpath entries yields ONE class from {@code
 * getProjectClasses}, and it is the copy {@code view.getClass} resolves — first entry wins, as a
 * classloader would.
 *
 * <p>The duplicate is not merely a cost. Every line number and every method body in the output goes
 * through {@code view.getClass}, which answers with one copy; so if the class list is drawn from
 * the other copy, an edge can name a signature whose line range was read out of a different file of
 * the same name. On a classpath assembled from many deployable units this is the normal case, not
 * an edge case — shared utility classes are repackaged into every unit that uses them.
 *
 * <p>The two copies here differ in their method set, which is what makes "which copy won"
 * observable at all.
 */
class BytecodeTracerShadowedClassesTest {

  private static final String PREFIX = "com.example.shadow";
  private static final String DUP = PREFIX + ".Dup";

  /**
   * Pinned, and must be: SootUp's ASM reads no class file newer than Java 21 (major 65), and on a
   * newer toolchain a bare {@code javac} emits something it cannot read. SootUp does not fail on
   * that — it logs a WARN and silently skips the class, so both copies would be absent and "which
   * copy won" would have no answer at all.
   */
  private static final String FIXTURE_RELEASE = "21";

  @TempDir Path tmp;

  /** Compiles a {@code Dup} declaring exactly {@code methods}, into its own output directory. */
  private Path copyDeclaring(String name, String... methods) throws Exception {
    Path srcDir = Files.createDirectories(tmp.resolve(name + "-src"));
    StringBuilder body = new StringBuilder("package " + PREFIX + ";\n\npublic class Dup {\n");
    for (String m : methods) {
      body.append("  public int ").append(m).append("() {\n    return 1;\n  }\n");
    }
    body.append("}\n");
    Path src = srcDir.resolve("Dup.java");
    Files.writeString(src, body);

    Path out = Files.createDirectories(tmp.resolve(name));
    int rc =
        javax.tools.ToolProvider.getSystemJavaCompiler()
            .run(
                null,
                null,
                null,
                "--release",
                FIXTURE_RELEASE,
                "-d",
                out.toString(),
                src.toString());
    assertEquals(0, rc, "fixture compilation must succeed");
    return out;
  }

  private static List<String> methodNames(JavaSootClass c) {
    return c.getMethods().stream().map(m -> m.getName()).sorted().toList();
  }

  private static BytecodeTracer tracer(Path first, Path second) {
    return new BytecodeTracer(first + ":" + second, List.of(PREFIX), null);
  }

  private static JavaSootClass onlyDup(BytecodeTracer tracer) {
    List<JavaSootClass> classes =
        tracer.getProjectClasses().stream()
            .filter(c -> c.getType().getFullyQualifiedName().equals(DUP))
            .toList();
    assertEquals(1, classes.size(), "one class per fully-qualified name: " + classes);
    return classes.get(0);
  }

  @Test
  void aShadowedClassIsReturnedOnceAndTheFirstEntryWins() throws Exception {
    Path onlyA = copyDeclaring("first", "a");
    Path aAndB = copyDeclaring("second", "a", "b");

    assertEquals(List.of("<init>", "a"), methodNames(onlyDup(tracer(onlyA, aAndB))));
  }

  @Test
  void reversingTheClasspathReversesWhichCopyWins() throws Exception {
    Path onlyA = copyDeclaring("first", "a");
    Path aAndB = copyDeclaring("second", "a", "b");

    assertEquals(List.of("<init>", "a", "b"), methodNames(onlyDup(tracer(aAndB, onlyA))));
  }

  @Test
  void theCopyReturnedIsTheCopyTheRestOfTheAnalysisResolves() throws Exception {
    // The point of the collapse: agreement with view.getClass by construction, rather than by
    // assuming the enumeration order matches the classpath order.
    Path onlyA = copyDeclaring("first", "a");
    Path aAndB = copyDeclaring("second", "a", "b");
    BytecodeTracer tracer = tracer(onlyA, aAndB);

    JavaSootClass resolved =
        tracer
            .getView()
            .getClass(JavaIdentifierFactory.getInstance().getClassType(DUP))
            .orElseThrow();

    assertEquals(methodNames(resolved), methodNames(onlyDup(tracer)));
  }

  @Test
  void anUnshadowedClasspathIsUnaffected() throws Exception {
    Path onlyA = copyDeclaring("first", "a");
    BytecodeTracer tracer = new BytecodeTracer(onlyA.toString(), List.of(PREFIX), null);

    assertEquals(1, tracer.getProjectClasses().size());
    assertEquals(List.of("<init>", "a"), methodNames(onlyDup(tracer)));
  }
}
