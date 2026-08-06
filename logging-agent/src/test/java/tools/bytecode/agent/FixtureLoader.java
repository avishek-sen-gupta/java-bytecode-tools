package tools.bytecode.agent;

/**
 * Child-first for one named class only: the target is defined from the transformed bytes, and
 * everything else — including an instrumented class's superclass — delegates to the parent, so the
 * parent never loads an uninstrumented copy of the target.
 */
final class FixtureLoader extends ClassLoader {

  private final String target;
  private final byte[] bytes;

  FixtureLoader(ClassLoader parent, String target, byte[] bytes) {
    super(parent);
    this.target = target;
    this.bytes = bytes;
  }

  @Override
  protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
    if (!name.equals(target)) {
      return super.loadClass(name, resolve);
    }
    Class<?> loaded = findLoadedClass(name);
    Class<?> c = loaded != null ? loaded : defineClass(name, bytes, 0, bytes.length);
    if (resolve) {
      resolveClass(c);
    }
    return c;
  }
}
