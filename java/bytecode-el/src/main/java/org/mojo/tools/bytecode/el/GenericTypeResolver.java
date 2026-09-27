package org.mojo.tools.bytecode.el;

import java.lang.reflect.GenericArrayType;
import java.lang.reflect.Method;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.lang.reflect.TypeVariable;
import java.lang.reflect.WildcardType;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Resolves generic element/value types from getter return types. For example: List&lt;OrderItem&gt;
 * -&gt; OrderItem, Map&lt;String, Account&gt; -&gt; Account.
 *
 * <p>The receiver-aware methods take the type the chain was standing on, not just the method,
 * because a type variable has no meaning without it: {@code T getPayload()} declared on {@code
 * Base<T>} is only {@code Payload} by way of {@code Sub extends Base<Payload>}.
 */
public class GenericTypeResolver {

  /** The getter's return type as seen through {@code receiver}, with type variables substituted. */
  public static Class<?> resolveReturnType(Class<?> receiver, Method getter) {
    Class<?> resolved = substitute(getter.getGenericReturnType(), bindings(receiver));
    return resolved != null ? resolved : getter.getReturnType();
  }

  /**
   * The element type of a collection, map value, or array returned by {@code getter}, as seen
   * through {@code receiver}. Null when the return type is not indexable.
   */
  public static Class<?> resolveElementType(Class<?> receiver, Method getter) {
    Map<TypeVariable<?>, Type> env = bindings(receiver);
    Type returnType = getter.getGenericReturnType();

    if (returnType instanceof ParameterizedType pt && pt.getRawType() instanceof Class<?> raw) {
      Type[] args = pt.getActualTypeArguments();
      if (Map.class.isAssignableFrom(raw) && args.length >= 2) return substitute(args[1], env);
      if ((List.class.isAssignableFrom(raw)
              || Set.class.isAssignableFrom(raw)
              || Iterable.class.isAssignableFrom(raw))
          && args.length >= 1) {
        return substitute(args[0], env);
      }
    }

    Class<?> erased = resolveReturnType(receiver, getter);
    return erased.isArray() ? erased.getComponentType() : null;
  }

  public static Class<?> resolveElementType(Method getter) {
    return resolveElementType(getter.getDeclaringClass(), getter);
  }

  /**
   * Type-variable bindings visible at {@code receiver}. Walks the generic superclass and interface
   * chain, binding each parameterised ancestor's type parameters to its actual arguments, and
   * substituting bindings already collected nearer the receiver so a variable forwarded through
   * several levels still lands on a concrete type.
   */
  private static Map<TypeVariable<?>, Type> bindings(Class<?> receiver) {
    Map<TypeVariable<?>, Type> env = new HashMap<>();
    Deque<Class<?>> queue = new ArrayDeque<>();
    Set<Class<?>> seen = new HashSet<>();
    queue.add(receiver);

    while (!queue.isEmpty()) {
      Class<?> current = queue.poll();
      if (current == null || !seen.add(current)) continue;

      List<Type> ancestors = new ArrayList<>();
      if (current.getGenericSuperclass() != null) ancestors.add(current.getGenericSuperclass());
      ancestors.addAll(List.of(current.getGenericInterfaces()));

      for (Type ancestor : ancestors) {
        if (ancestor instanceof ParameterizedType pt && pt.getRawType() instanceof Class<?> raw) {
          TypeVariable<?>[] params = raw.getTypeParameters();
          Type[] args = pt.getActualTypeArguments();
          for (int i = 0; i < Math.min(params.length, args.length); i++) {
            Type bound = args[i];
            env.put(
                params[i],
                bound instanceof TypeVariable<?> tv ? env.getOrDefault(tv, bound) : bound);
          }
          queue.add(raw);
        } else if (ancestor instanceof Class<?> raw) {
          queue.add(raw);
        }
      }
    }
    return env;
  }

  /** Null when the type cannot be reduced to a useful concrete class; Object counts as useless. */
  private static Class<?> substitute(Type type, Map<TypeVariable<?>, Type> env) {
    if (type instanceof Class<?> c) return c == Object.class ? null : c;
    if (type instanceof TypeVariable<?> tv) {
      Type bound = env.get(tv);
      return bound == null || bound == tv ? null : substitute(bound, env);
    }
    if (type instanceof ParameterizedType pt) return substitute(pt.getRawType(), env);
    if (type instanceof GenericArrayType gat) {
      Class<?> component = substitute(gat.getGenericComponentType(), env);
      return component == null ? null : component.arrayType();
    }
    if (type instanceof WildcardType wt) {
      Type[] upper = wt.getUpperBounds();
      return upper.length == 0 ? null : substitute(upper[0], env);
    }
    return null;
  }
}
