package org.mojo.tools.bytecode.artifact;

import java.lang.reflect.GenericArrayType;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.lang.reflect.TypeVariable;
import java.lang.reflect.WildcardType;
import java.util.Arrays;
import java.util.List;

/** Pure function: converts a {@code java.lang.reflect.Type} into a {@link TypeTree}. */
public final class GenericTypeTreeBuilder {

  private GenericTypeTreeBuilder() {}

  public static TypeTree build(Type type) {
    if (type instanceof ParameterizedType pt) {
      String rawName = ((Class<?>) pt.getRawType()).getName();
      List<TypeTree> args =
          Arrays.stream(pt.getActualTypeArguments()).map(GenericTypeTreeBuilder::build).toList();
      return new TypeTree.Parameterized(rawName, args);
    }
    if (type instanceof GenericArrayType gat) {
      return new TypeTree.ArrayType(build(gat.getGenericComponentType()));
    }
    if (type instanceof WildcardType wt) {
      List<TypeTree> upper =
          Arrays.stream(wt.getUpperBounds()).map(GenericTypeTreeBuilder::build).toList();
      List<TypeTree> lower =
          Arrays.stream(wt.getLowerBounds()).map(GenericTypeTreeBuilder::build).toList();
      return new TypeTree.Wildcard(upper, lower);
    }
    if (type instanceof TypeVariable<?> tv) {
      return new TypeTree.TypeVar(tv.getName());
    }
    if (type instanceof Class<?> cls) {
      if (cls.isArray()) {
        return new TypeTree.ArrayType(build(cls.getComponentType()));
      }
      return new TypeTree.ClassType(cls.getName());
    }
    return new TypeTree.ClassType(type.getTypeName());
  }
}
