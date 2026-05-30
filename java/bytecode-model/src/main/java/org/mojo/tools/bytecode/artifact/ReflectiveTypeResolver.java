package org.mojo.tools.bytecode.artifact;

import java.lang.reflect.Method;
import java.util.Arrays;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Resolves generic type information for methods via Java reflection. Falls back to erased types
 * with a warning when reflection fails.
 */
public class ReflectiveTypeResolver {

  private static final Logger log = LoggerFactory.getLogger(ReflectiveTypeResolver.class);

  private final ClassLoader loader;

  public ReflectiveTypeResolver(ClassLoader loader) {
    this.loader = loader;
  }

  public record MethodTypes(TypeTree returnType, List<TypeTree> paramTypes) {}

  /**
   * Resolves the generic return type and parameter types for a method.
   *
   * @param className fully qualified class name
   * @param methodName method name
   * @param erasedParamTypes erased parameter type names for disambiguation
   * @return resolved types, or erased fallback if reflection fails
   */
  public MethodTypes resolveMethod(
      String className, String methodName, List<String> erasedParamTypes) {
    try {
      Class<?> cls = Class.forName(className, false, loader);
      Method method = findMethod(cls, methodName, erasedParamTypes);

      TypeTree returnType = GenericTypeTreeBuilder.build(method.getGenericReturnType());
      List<TypeTree> paramTypes =
          Arrays.stream(method.getGenericParameterTypes())
              .map(GenericTypeTreeBuilder::build)
              .toList();

      return new MethodTypes(returnType, paramTypes);
    } catch (ReflectiveOperationException | NoClassDefFoundError | TypeNotPresentException e) {
      log.warn(
          "Generic type info unavailable for {}.{}({}): {}",
          className,
          methodName,
          String.join(", ", erasedParamTypes),
          e.getMessage());
      return buildErasedFallback(erasedParamTypes);
    }
  }

  private Method findMethod(Class<?> cls, String methodName, List<String> erasedParamTypes)
      throws NoSuchMethodException {
    for (Method m : cls.getDeclaredMethods()) {
      if (!m.getName().equals(methodName)) continue;
      Class<?>[] params = m.getParameterTypes();
      if (params.length != erasedParamTypes.size()) continue;

      boolean match = true;
      for (int i = 0; i < params.length; i++) {
        if (!params[i].getName().equals(erasedParamTypes.get(i))) {
          match = false;
          break;
        }
      }
      if (match) return m;
    }
    throw new NoSuchMethodException(
        methodName + "(" + String.join(", ", erasedParamTypes) + ") in " + cls.getName());
  }

  private MethodTypes buildErasedFallback(List<String> erasedParamTypes) {
    TypeTree returnType = new TypeTree.ClassType("void");
    List<TypeTree> paramTypes =
        erasedParamTypes.stream().map(name -> (TypeTree) new TypeTree.ClassType(name)).toList();
    return new MethodTypes(returnType, paramTypes);
  }
}
