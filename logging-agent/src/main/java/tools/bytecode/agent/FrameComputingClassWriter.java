package tools.bytecode.agent;

import org.objectweb.asm.ClassWriter;

/**
 * COMPUTE_FRAMES resolves merged types by classloading, and the agent's own loader cannot see the
 * classes it instruments. Resolving through the loader that owns the class under transformation lets
 * a merge of two related types name their real common superclass; naming java/lang/Object instead
 * writes a frame the verifier rejects at the next invocation on the merged value.
 */
final class FrameComputingClassWriter extends ClassWriter {

  private final ClassLoader loader;

  FrameComputingClassWriter(ClassLoader loader) {
    super(COMPUTE_FRAMES);
    this.loader = loader == null ? ClassLoader.getSystemClassLoader() : loader;
  }

  @Override
  protected ClassLoader getClassLoader() {
    return loader;
  }
}
