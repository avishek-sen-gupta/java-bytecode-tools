package tools.bytecode.agent;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Map;

/**
 * Binds a user class by method shape rather than by type, so the hook needs no compile-time
 * knowledge of the agent and the application's build is untouched.
 *
 * <p>Resolution happens once, in premain. A missing class, a missing no-arg constructor, or either
 * method absent with the exact signature aborts the JVM rather than degrading silently.
 */
public final class ReflectiveCallHook implements CallHookBinding {

  private static final String EXPECTED_SHAPE =
      "expected exactly:\n"
          + "  public boolean interestedIn(String owner, String name, String descriptor)\n"
          + "  public Map<String,String> onCall(String owner, String name, String descriptor,"
          + " Object[] args)";

  private final Object hook;
  private final Method interestedIn;
  private final Method onCall;

  public ReflectiveCallHook(String className) {
    Class<?> type = load(className);
    this.hook = instantiate(type, className);
    this.interestedIn =
        method(type, className, "interestedIn", String.class, String.class, String.class);
    this.onCall =
        method(type, className, "onCall", String.class, String.class, String.class, Object[].class);
  }

  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return (boolean) invoke(interestedIn, owner, name, descriptor);
  }

  @Override
  @SuppressWarnings("unchecked")
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    return (Map<String, String>) invoke(onCall, owner, name, descriptor, args);
  }

  private Class<?> load(String className) {
    try {
      return Class.forName(className, true, ClassLoader.getSystemClassLoader());
    } catch (ClassNotFoundException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " is not on the system classpath");
    }
  }

  private Object instantiate(Class<?> type, String className) {
    try {
      return type.getDeclaredConstructor().newInstance();
    } catch (ReflectiveOperationException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " needs a public no-arg constructor", e);
    }
  }

  private Method method(Class<?> type, String className, String name, Class<?>... params) {
    try {
      return type.getMethod(name, params);
    } catch (NoSuchMethodException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " has no usable " + name + " — " + EXPECTED_SHAPE);
    }
  }

  /**
   * Unwraps InvocationTargetException so a hook's own failure surfaces as itself. A hook that
   * swallowed or disguised its exceptions would let conclusions be drawn from an event stream with
   * unmarked holes in it.
   */
  private Object invoke(Method method, Object... args) {
    try {
      return method.invoke(hook, args);
    } catch (InvocationTargetException e) {
      Throwable cause = e.getCause();
      if (cause instanceof RuntimeException runtime) {
        throw runtime;
      }
      if (cause instanceof Error error) {
        throw error;
      }
      throw new IllegalStateException(cause);
    } catch (IllegalAccessException e) {
      throw new IllegalStateException(e);
    }
  }
}
