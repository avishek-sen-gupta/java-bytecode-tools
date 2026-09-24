package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.source.tree.MethodTree;
import com.sun.source.util.TreePathScanner;
import java.lang.reflect.Executable;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.lang.model.element.ExecutableElement;
import javax.tools.ToolProvider;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;
import org.junit.jupiter.api.io.TempDir;

/**
 * Ground truth is the bytecode: the fixture is compiled with javac and each class's constructors
 * and methods are read back by reflection, whose parameter lists include the synthetic parameters
 * javac adds. If an expected value here disagrees with reflection, the table in the spec is wrong
 * for this JDK — stop and report rather than bending the namer to fit.
 */
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class SignatureNamerTest {
  private static final List<String> CLASSES =
      List.of(
          "demo.Sigs",
          "demo.Sigs$Inner",
          "demo.Sigs$Nested",
          "demo.Sigs$Color",
          "demo.Sigs$1",
          "demo.Sigs$2",
          "demo.Sigs$3");

  private AttributedSources sources;
  private SignatureNamer namer;
  private Map<String, MethodSignature> byValue;
  private Set<String> bytecode;

  @BeforeAll
  void compile(@TempDir Path classes) throws Exception {
    FixtureCompiler fixtures = new FixtureCompiler();
    sources = fixtures.compile("signatures");
    namer = new SignatureNamer(sources);
    byValue =
        declaredExecutables().stream()
            .map(namer::of)
            .collect(Collectors.toMap(MethodSignature::value, Function.identity()));
    Path source = fixtures.fixtureDir("signatures").resolve("demo/Sigs.java");
    int javac =
        ToolProvider.getSystemJavaCompiler()
            .run(null, null, null, "-d", classes.toString(), source.toString());
    assertEquals(0, javac);
    bytecode = reflectedSignatures(classes);
  }

  private List<ExecutableElement> declaredExecutables() {
    List<ExecutableElement> found = new ArrayList<>();
    sources
        .units()
        .forEach(
            unit ->
                new TreePathScanner<Void, Void>() {
                  @Override
                  public Void visitMethod(MethodTree tree, Void unused) {
                    found.add((ExecutableElement) sources.trees().getElement(getCurrentPath()));
                    return super.visitMethod(tree, unused);
                  }
                }.scan(unit, null));
    return found;
  }

  private Set<String> reflectedSignatures(Path classes) throws Exception {
    try (URLClassLoader loader = new URLClassLoader(new URL[] {classes.toUri().toURL()})) {
      return CLASSES.stream()
          .map(name -> load(name, loader))
          .flatMap(
              c ->
                  Stream.concat(
                      Arrays.stream(c.getDeclaredConstructors()),
                      Arrays.stream(c.getDeclaredMethods())))
          .map(this::reflected)
          .collect(Collectors.toSet());
    }
  }

  private Class<?> load(String name, ClassLoader loader) {
    try {
      return Class.forName(name, false, loader);
    } catch (ClassNotFoundException e) {
      throw new IllegalStateException("javac did not emit " + name, e);
    }
  }

  private String reflected(Executable e) {
    boolean constructor = e instanceof java.lang.reflect.Constructor;
    String ret =
        constructor ? "void" : ((java.lang.reflect.Method) e).getReturnType().getTypeName();
    String name = constructor ? "<init>" : e.getName();
    String params =
        Arrays.stream(e.getParameterTypes())
            .map(Class::getTypeName)
            .collect(Collectors.joining(","));
    return "<" + e.getDeclaringClass().getName() + ": " + ret + " " + name + "(" + params + ")>";
  }

  @Test
  void everyExactSignatureExistsInTheBytecode() {
    List<String> exact =
        byValue.values().stream()
            .filter(s -> !s.approximate())
            .map(MethodSignature::value)
            .toList();

    assertEquals(14, exact.size(), exact.toString());
    assertEquals(List.of(), exact.stream().filter(s -> !bytecode.contains(s)).toList());
  }

  @Test
  void syntheticAndErasedParametersAreJvmExact() {
    assertTrue(byValue.containsKey("<demo.Sigs$Inner: void <init>(demo.Sigs,int)>"));
    assertTrue(byValue.containsKey("<demo.Sigs$Nested: void <init>(long)>"));
    assertTrue(byValue.containsKey("<demo.Sigs$Color: void <init>(java.lang.String,int)>"));
    assertTrue(
        byValue.containsKey(
            "<demo.Sigs: java.lang.Number generic(java.lang.Number,java.util.List)>"));
    assertTrue(byValue.containsKey("<demo.Sigs: void arrays(int[],java.lang.String[][])>"));
    assertTrue(byValue.containsKey("<demo.Sigs: void varargs(java.lang.String[])>"));
  }

  @Test
  void anonymousConstructorsAreApproximateAndMissCapturedVariables() {
    MethodSignature plain = byValue.get("<demo.Sigs$1: void <init>(demo.Sigs)>");
    MethodSignature capturing = byValue.get("<demo.Sigs$2: void <init>(demo.Sigs)>");
    MethodSignature fromStatic = byValue.get("<demo.Sigs$3: void <init>()>");

    assertTrue(plain.approximate() && capturing.approximate() && fromStatic.approximate());
    assertTrue(bytecode.contains(plain.value()));
    assertTrue(bytecode.contains(fromStatic.value()));
    assertFalse(bytecode.contains(capturing.value()));
    assertTrue(bytecode.contains("<demo.Sigs$2: void <init>(demo.Sigs,int)>"));
  }

  @Test
  void libraryInnerClassConstructorTakesItsEnclosingInstance(@TempDir Path tmp) throws Exception {
    java.nio.file.Path lib = tmp.resolve("lib/libp/Outer.java");
    java.nio.file.Files.createDirectories(lib.getParent());
    java.nio.file.Files.writeString(
        lib, "package libp; public class Outer { public class Inner {} }");
    java.nio.file.Path user = tmp.resolve("src/demo/U.java");
    java.nio.file.Files.createDirectories(user.getParent());
    java.nio.file.Files.writeString(
        user, "package demo; class U { Object f(libp.Outer o) { return o.new Inner(); } }");
    Path libClasses = tmp.resolve("classes");
    assertEquals(
        0,
        ToolProvider.getSystemJavaCompiler()
            .run(null, null, null, "-d", libClasses.toString(), lib.toString()));
    AttributedSources withLibrary =
        new SourceModel(ToolProvider.getSystemJavaCompiler())
            .compile(
                List.of(user),
                List.of(libClasses.toString()),
                java.nio.charset.StandardCharsets.UTF_8);
    ExecutableElement constructor =
        javax.lang.model.util.ElementFilter.constructorsIn(
                withLibrary.elements().getTypeElement("libp.Outer.Inner").getEnclosedElements())
            .get(0);

    assertEquals(
        "<libp.Outer$Inner: void <init>(libp.Outer)>",
        new SignatureNamer(withLibrary).of(constructor).value());
  }

  @Test
  void classInitializerSignature() {
    assertEquals(
        new MethodSignature("<demo.Sigs: void <clinit>()>", false),
        namer.classInitializer(sources.elements().getTypeElement("demo.Sigs")));
  }
}
