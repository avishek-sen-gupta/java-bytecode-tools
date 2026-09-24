package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Set;
import java.util.stream.Collectors;
import javax.lang.model.type.TypeMirror;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class HierarchyIndexTest {
  private AttributedSources sources;
  private SignatureNamer namer;
  private HierarchyIndex hierarchy;

  @BeforeAll
  void compile() {
    sources = new FixtureCompiler().compile("calls");
    namer = new SignatureNamer(sources);
    hierarchy = new HierarchyIndex(sources, namer);
  }

  private TypeMirror type(String name) {
    return sources.elements().getTypeElement(name).asType();
  }

  private Set<String> subtypes(String name) {
    return hierarchy.concreteSubtypesOf(type(name)).stream()
        .map(namer::binaryName)
        .collect(Collectors.toSet());
  }

  @Test
  void concreteSourceSubtypesPerType() {
    assertEquals(Set.of("demo.Circle", "demo.Square"), subtypes("demo.Shape"));
    assertEquals(Set.of("demo.Dog"), subtypes("demo.Animal"));
    assertEquals(Set.of("demo.Box"), subtypes("java.lang.Iterable"));
    assertEquals(Set.of(), subtypes("java.util.List"));
  }

  @Test
  void interfaceDiamondsDoNotExplode(@org.junit.jupiter.api.io.TempDir java.nio.file.Path tmp)
      throws Exception {
    int levels = 22;
    String interfaces =
        java.util.stream.IntStream.rangeClosed(1, levels)
            .mapToObj(
                k ->
                    "interface A%d extends L%d {} interface B%d extends L%d {} interface L%d extends A%d, B%d {}"
                        .formatted(k, k - 1, k, k - 1, k, k, k))
            .collect(Collectors.joining("\n"));
    java.nio.file.Path file = tmp.resolve("demo/D.java");
    java.nio.file.Files.createDirectories(file.getParent());
    java.nio.file.Files.writeString(
        file,
        "package demo;\ninterface L0 {}\n"
            + interfaces
            + "\nclass C implements L"
            + levels
            + " {}\n");
    AttributedSources deep =
        new SourceModel(javax.tools.ToolProvider.getSystemJavaCompiler())
            .compile(
                java.util.List.of(file),
                java.util.List.of(),
                java.nio.charset.StandardCharsets.UTF_8);

    HierarchyIndex index =
        org.junit.jupiter.api.Assertions.assertTimeoutPreemptively(
            java.time.Duration.ofSeconds(5),
            () -> new HierarchyIndex(deep, new SignatureNamer(deep)));

    assertEquals(
        Set.of("demo.C"),
        index.concreteSubtypesOf(deep.elements().getTypeElement("demo.L0").asType()).stream()
            .map(t -> t.getQualifiedName().toString())
            .collect(Collectors.toSet()));
  }

  @Test
  void skipsClassesJavacNeverEntered() {
    AttributedSources duplicated = new FixtureCompiler().compileAllowingErrors("duplicate");
    SignatureNamer duplicateNamer = new SignatureNamer(duplicated);

    HierarchyIndex index = new HierarchyIndex(duplicated, duplicateNamer);

    assertEquals(
        Set.of("demo.Page"),
        index
            .concreteSubtypesOf(duplicated.elements().getTypeElement("demo.Base").asType())
            .stream()
            .map(duplicateNamer::binaryName)
            .collect(Collectors.toSet()));
  }

  @Test
  void knowsWhichTypesHaveSource() {
    assertTrue(hierarchy.declaredInSource(type("demo.Shape")));
    assertFalse(hierarchy.declaredInSource(type("java.util.List")));
  }
}
