package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;

class CachedHierarchyJavaViewTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  private CachedHierarchyJavaView newView() {
    AnalysisInputLocation location = new JavaClassPathAnalysisInputLocation(CP);
    return new CachedHierarchyJavaView(List.of(location));
  }

  @Test
  void getTypeHierarchyReturnsCachingTypeHierarchy() {
    CachedHierarchyJavaView view = newView();

    assertInstanceOf(CachingTypeHierarchy.class, view.getTypeHierarchy());
  }

  @Test
  void getTypeHierarchyReturnsSameInstanceAcrossCalls() {
    CachedHierarchyJavaView view = newView();

    TypeHierarchy first = view.getTypeHierarchy();
    TypeHierarchy second = view.getTypeHierarchy();

    assertSame(first, second, "wrapper must be memoized so the subtypesOf cache persists");
  }

  @Test
  void subtypesOfResolvesRealHierarchyThroughCache() {
    CachedHierarchyJavaView view = newView();
    ClassType topIface = view.getIdentifierFactory().getClassType("com.example.app.TopIface");

    List<ClassType> first = view.getTypeHierarchy().subtypesOf(topIface).toList();
    List<ClassType> second = view.getTypeHierarchy().subtypesOf(topIface).toList();

    assertEquals(first, second);
    assertTrue(
        first.stream().anyMatch(c -> c.getFullyQualifiedName().equals("com.example.app.DeepImpl")),
        "TopIface subtypes should include DeepImpl (depth-3 transitive implementer), got: "
            + first);
  }
}
