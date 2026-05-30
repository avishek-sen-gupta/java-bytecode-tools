package org.mojo.tools.bytecode.artifact;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ReflectiveTypeResolverTest {

  // Fixture: a class with various generic method signatures
  @SuppressWarnings("unused")
  public static class Fixture {
    public List<String> getNames() {
      return List.of();
    }

    public Map<String, List<Integer>> getNestedMap() {
      return Map.of();
    }

    public String getPlain() {
      return "";
    }

    public int getPrimitive() {
      return 0;
    }

    public void doSomething(List<String> names, int count) {}

    // Overloaded methods to test disambiguation
    public void process(String input) {}

    public void process(String input, int count) {}
  }

  private final ReflectiveTypeResolver resolver =
      new ReflectiveTypeResolver(Fixture.class.getClassLoader());

  @Test
  void resolves_parameterized_return_type() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "getNames",
            List.of());

    assertInstanceOf(TypeTree.Parameterized.class, result.returnType());
    TypeTree.Parameterized p = (TypeTree.Parameterized) result.returnType();
    assertEquals("java.util.List", p.rawType());
    assertEquals(1, p.args().size());
    assertEquals("java.lang.String", ((TypeTree.ClassType) p.args().get(0)).fqcn());
  }

  @Test
  void resolves_nested_parameterized_return_type() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "getNestedMap",
            List.of());

    assertInstanceOf(TypeTree.Parameterized.class, result.returnType());
    TypeTree.Parameterized outer = (TypeTree.Parameterized) result.returnType();
    assertEquals("java.util.Map", outer.rawType());
    assertEquals(2, outer.args().size());
    assertInstanceOf(TypeTree.Parameterized.class, outer.args().get(1));
  }

  @Test
  void resolves_plain_class_return_type() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "getPlain",
            List.of());

    assertInstanceOf(TypeTree.ClassType.class, result.returnType());
    assertEquals("java.lang.String", ((TypeTree.ClassType) result.returnType()).fqcn());
  }

  @Test
  void resolves_primitive_return_type() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "getPrimitive",
            List.of());

    assertInstanceOf(TypeTree.ClassType.class, result.returnType());
    assertEquals("int", ((TypeTree.ClassType) result.returnType()).fqcn());
  }

  @Test
  void resolves_parameterized_parameter_types() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "doSomething",
            List.of("java.util.List", "int"));

    assertEquals(2, result.paramTypes().size());

    assertInstanceOf(TypeTree.Parameterized.class, result.paramTypes().get(0));
    TypeTree.Parameterized listParam = (TypeTree.Parameterized) result.paramTypes().get(0);
    assertEquals("java.util.List", listParam.rawType());
    assertEquals("java.lang.String", ((TypeTree.ClassType) listParam.args().get(0)).fqcn());

    assertInstanceOf(TypeTree.ClassType.class, result.paramTypes().get(1));
    assertEquals("int", ((TypeTree.ClassType) result.paramTypes().get(1)).fqcn());
  }

  @Test
  void disambiguates_overloaded_methods_by_param_count() {
    ReflectiveTypeResolver.MethodTypes oneParam =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "process",
            List.of("java.lang.String"));

    ReflectiveTypeResolver.MethodTypes twoParams =
        resolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "process",
            List.of("java.lang.String", "int"));

    assertEquals(1, oneParam.paramTypes().size());
    assertEquals(2, twoParams.paramTypes().size());
  }

  @Test
  void falls_back_on_no_class_def_found_error() {
    // Simulate a ClassLoader that throws NoClassDefFoundError when loading a class
    ClassLoader brokenLoader =
        new ClassLoader(Fixture.class.getClassLoader()) {
          @Override
          public Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (name.equals(
                "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture")) {
              throw new NoClassDefFoundError("javax.faces.model.SelectItem");
            }
            return super.loadClass(name, resolve);
          }
        };
    ReflectiveTypeResolver brokenResolver = new ReflectiveTypeResolver(brokenLoader);

    ReflectiveTypeResolver.MethodTypes result =
        brokenResolver.resolveMethod(
            "org.mojo.tools.bytecode.artifact.ReflectiveTypeResolverTest$Fixture",
            "getNames",
            List.of());

    // Should degrade gracefully to erased fallback, not throw
    assertInstanceOf(TypeTree.ClassType.class, result.returnType());
    assertEquals("void", ((TypeTree.ClassType) result.returnType()).fqcn());
  }

  @Test
  void falls_back_to_erased_types_for_unknown_class() {
    ReflectiveTypeResolver.MethodTypes result =
        resolver.resolveMethod(
            "com.nonexistent.FakeClass", "fakeMethod", List.of("java.lang.String", "int"));

    // Should produce erased ClassType nodes as fallback
    assertInstanceOf(TypeTree.ClassType.class, result.returnType());
    assertEquals("void", ((TypeTree.ClassType) result.returnType()).fqcn());
    assertEquals(2, result.paramTypes().size());
    assertEquals("java.lang.String", ((TypeTree.ClassType) result.paramTypes().get(0)).fqcn());
    assertEquals("int", ((TypeTree.ClassType) result.paramTypes().get(1)).fqcn());
  }
}
