package org.mojo.tools.bytecode.artifact;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import java.lang.reflect.Method;
import java.lang.reflect.Type;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class GenericTypeTreeBuilderTest {

  // === Test fixtures: methods with various generic signatures ===

  @SuppressWarnings("unused")
  interface Fixture {
    List<String> listOfString();

    Map<String, List<Integer>> nestedGeneric();

    String plainClass();

    int primitive();

    String[] plainArray();

    List<String>[] genericArray();

    <T> T typeVariable(T input);

    List<?> wildcardUnbounded();

    List<? extends Number> wildcardUpper();

    List<? super Integer> wildcardLower();
  }

  private Type returnType(String methodName) throws Exception {
    Method m = Fixture.class.getMethod(methodName);
    return m.getGenericReturnType();
  }

  @Test
  void builds_class_type_for_plain_class() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("plainClass"));
    assertInstanceOf(TypeTree.ClassType.class, tree);
    assertEquals("java.lang.String", ((TypeTree.ClassType) tree).fqcn());
  }

  @Test
  void builds_class_type_for_primitive() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("primitive"));
    assertInstanceOf(TypeTree.ClassType.class, tree);
    assertEquals("int", ((TypeTree.ClassType) tree).fqcn());
  }

  @Test
  void builds_parameterized_for_list_of_string() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("listOfString"));

    assertInstanceOf(TypeTree.Parameterized.class, tree);
    TypeTree.Parameterized p = (TypeTree.Parameterized) tree;
    assertEquals("java.util.List", p.rawType());
    assertEquals(1, p.args().size());

    assertInstanceOf(TypeTree.ClassType.class, p.args().get(0));
    assertEquals("java.lang.String", ((TypeTree.ClassType) p.args().get(0)).fqcn());
  }

  @Test
  void builds_nested_parameterized_for_map_of_string_to_list_of_integer() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("nestedGeneric"));

    assertInstanceOf(TypeTree.Parameterized.class, tree);
    TypeTree.Parameterized outer = (TypeTree.Parameterized) tree;
    assertEquals("java.util.Map", outer.rawType());
    assertEquals(2, outer.args().size());

    // Key: String
    assertInstanceOf(TypeTree.ClassType.class, outer.args().get(0));
    assertEquals("java.lang.String", ((TypeTree.ClassType) outer.args().get(0)).fqcn());

    // Value: List<Integer>
    assertInstanceOf(TypeTree.Parameterized.class, outer.args().get(1));
    TypeTree.Parameterized inner = (TypeTree.Parameterized) outer.args().get(1);
    assertEquals("java.util.List", inner.rawType());
    assertEquals(1, inner.args().size());
    assertEquals("java.lang.Integer", ((TypeTree.ClassType) inner.args().get(0)).fqcn());
  }

  @Test
  void builds_array_type_for_plain_array() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("plainArray"));

    assertInstanceOf(TypeTree.ArrayType.class, tree);
    TypeTree.ArrayType arr = (TypeTree.ArrayType) tree;
    assertInstanceOf(TypeTree.ClassType.class, arr.component());
    assertEquals("java.lang.String", ((TypeTree.ClassType) arr.component()).fqcn());
  }

  @Test
  void builds_array_type_for_generic_array() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("genericArray"));

    assertInstanceOf(TypeTree.ArrayType.class, tree);
    TypeTree.ArrayType arr = (TypeTree.ArrayType) tree;
    assertInstanceOf(TypeTree.Parameterized.class, arr.component());
    TypeTree.Parameterized inner = (TypeTree.Parameterized) arr.component();
    assertEquals("java.util.List", inner.rawType());
  }

  @Test
  void builds_type_var_for_generic_method() throws Exception {
    Method m = Fixture.class.getMethod("typeVariable", Object.class);
    TypeTree tree = GenericTypeTreeBuilder.build(m.getGenericReturnType());

    assertInstanceOf(TypeTree.TypeVar.class, tree);
    assertEquals("T", ((TypeTree.TypeVar) tree).name());
  }

  @Test
  void builds_wildcard_with_upper_bound() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("wildcardUpper"));

    assertInstanceOf(TypeTree.Parameterized.class, tree);
    TypeTree.Parameterized p = (TypeTree.Parameterized) tree;
    assertEquals(1, p.args().size());

    assertInstanceOf(TypeTree.Wildcard.class, p.args().get(0));
    TypeTree.Wildcard w = (TypeTree.Wildcard) p.args().get(0);
    assertEquals(1, w.upper().size());
    assertEquals("java.lang.Number", ((TypeTree.ClassType) w.upper().get(0)).fqcn());
    assertTrue(w.lower().isEmpty());
  }

  @Test
  void jackson_round_trip_preserves_type_tree() throws Exception {
    ObjectMapper mapper =
        new ObjectMapper().setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE);

    TypeTree original = GenericTypeTreeBuilder.build(returnType("nestedGeneric"));
    String json = mapper.writeValueAsString(original);
    TypeTree deserialized = mapper.readValue(json, TypeTree.class);

    // Verify structure survives round-trip
    assertInstanceOf(TypeTree.Parameterized.class, deserialized);
    TypeTree.Parameterized outer = (TypeTree.Parameterized) deserialized;
    assertEquals("java.util.Map", outer.rawType());
    assertEquals(2, outer.args().size());

    // Verify JSON contains kind discriminator
    assertTrue(json.contains("\"kind\""));
    assertTrue(json.contains("\"parameterized\""));
    assertTrue(json.contains("\"class\""));
  }

  @Test
  void builds_wildcard_with_lower_bound() throws Exception {
    TypeTree tree = GenericTypeTreeBuilder.build(returnType("wildcardLower"));

    assertInstanceOf(TypeTree.Parameterized.class, tree);
    TypeTree.Parameterized p = (TypeTree.Parameterized) tree;

    assertInstanceOf(TypeTree.Wildcard.class, p.args().get(0));
    TypeTree.Wildcard w = (TypeTree.Wildcard) p.args().get(0);
    assertEquals(1, w.lower().size());
    assertEquals("java.lang.Integer", ((TypeTree.ClassType) w.lower().get(0)).fqcn());
  }
}
