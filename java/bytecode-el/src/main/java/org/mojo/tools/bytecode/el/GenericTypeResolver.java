package org.mojo.tools.bytecode.el;

import java.lang.reflect.Method;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Resolves generic element/value types from getter return types. For example: List<OrderItem> ->
 * OrderItem, Map<String, Account> -> Account.
 */
public class GenericTypeResolver {

  public static Class<?> resolveElementType(Method getter) {
    Type returnType = getter.getGenericReturnType();

    if (returnType instanceof ParameterizedType) {
      ParameterizedType pt = (ParameterizedType) returnType;
      Type rawType = pt.getRawType();
      Type[] typeArgs = pt.getActualTypeArguments();

      if (rawType instanceof Class<?>) {
        Class<?> rawClass = (Class<?>) rawType;
        if (Map.class.isAssignableFrom(rawClass)) {
          if (typeArgs.length >= 2) {
            return toClass(typeArgs[1]);
          }
        } else if (List.class.isAssignableFrom(rawClass)
            || Set.class.isAssignableFrom(rawClass)
            || Iterable.class.isAssignableFrom(rawClass)) {
          if (typeArgs.length >= 1) {
            return toClass(typeArgs[0]);
          }
        }
      }
    }

    Class<?> returnClass = getter.getReturnType();
    if (returnClass.isArray()) {
      return returnClass.getComponentType();
    }

    return null;
  }

  private static Class<?> toClass(Type type) {
    if (type instanceof Class<?>) {
      Class<?> clazz = (Class<?>) type;
      if (clazz == Object.class) return null;
      return clazz;
    }
    if (type instanceof ParameterizedType) {
      Type raw = ((ParameterizedType) type).getRawType();
      if (raw instanceof Class<?>) return (Class<?>) raw;
    }
    return null;
  }
}
