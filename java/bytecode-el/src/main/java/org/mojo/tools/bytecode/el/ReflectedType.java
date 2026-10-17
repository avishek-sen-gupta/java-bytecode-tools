package org.mojo.tools.bytecode.el;

import java.beans.IntrospectionException;
import java.beans.Introspector;
import java.beans.PropertyDescriptor;
import java.lang.reflect.Method;

/** Today's behaviour, behind the interface. The fast path, and authoritative when it works. */
public final class ReflectedType implements TypeModel {

  private static final String VOID_RETURN = "void";

  private final Class<?> type;

  private ReflectedType(Class<?> type) {
    this.type = type;
  }

  public static TypeModel of(Class<?> type) {
    return new ReflectedType(type);
  }

  @Override
  public String name() {
    return type.getName();
  }

  @Override
  public boolean complete() {
    return true;
  }

  @Override
  public ResolvedMember member(String property) {
    Method found = readMethodOf(property);
    if (found == null) found = noArgMethod(property);
    if (found == null) return ResolvedMember.NONE;

    Class<?> returnType = GenericTypeResolver.resolveReturnType(type, found);
    Class<?> elementType = GenericTypeResolver.resolveElementType(type, found);
    return new ResolvedMember(
        found.getDeclaringClass().getName(),
        found.getName(),
        found.getReturnType() == void.class ? VOID_RETURN : returnType.getName(),
        ReflectedType.of(returnType),
        elementType == null ? "" : elementType.getName(),
        elementType == null ? OpaqueType.UNKNOWN : ReflectedType.of(elementType));
  }

  private Method readMethodOf(String name) {
    try {
      for (PropertyDescriptor pd :
          Introspector.getBeanInfo(type, Introspector.IGNORE_ALL_BEANINFO)
              .getPropertyDescriptors()) {
        if (pd.getName().equals(name) && pd.getReadMethod() != null) {
          return pd.getReadMethod();
        }
      }
    } catch (IntrospectionException ignored) {
    }
    return null;
  }

  /**
   * getMethod resolves an override to its most derived declaration, which getMethods() does not
   * order, and returns the covariant method rather than the bridge its subclass also carries.
   */
  private Method noArgMethod(String name) {
    try {
      return type.getMethod(name);
    } catch (NoSuchMethodException e) {
      return null;
    }
  }
}
