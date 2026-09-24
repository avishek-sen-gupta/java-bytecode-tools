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
  void knowsWhichTypesHaveSource() {
    assertTrue(hierarchy.declaredInSource(type("demo.Shape")));
    assertFalse(hierarchy.declaredInSource(type("java.util.List")));
  }
}
