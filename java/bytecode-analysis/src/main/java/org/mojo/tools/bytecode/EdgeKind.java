package org.mojo.tools.bytecode;

/**
 * What kind of call-graph edge a statement produces, and so which inverse rule can reach it.
 *
 * <p>The first four are invoke edges, resolved by {@code
 * ClassHierarchyAnalysisAlgorithm.resolveCall}. The last three are class-initialisation edges,
 * drawn by {@code AbstractCallGraphAlgorithm.resolveAllStaticInitializerCalls} from statements that
 * are not calls at all — the JVM runs a {@code <clinit>} when a class is first touched, and
 * touching it looks like a field read, a static call, or a {@code new}.
 *
 * <p>{@code JDynamicInvokeExpr} has no member on purpose: CHA resolves it to nothing, so it is
 * dropped at index time rather than represented and filtered later.
 */
public enum EdgeKind {
  STATIC,
  SPECIAL,
  VIRTUAL,
  INTERFACE,

  /** Reading or writing a static field of the class, which forces its initialiser to run. */
  STATIC_FIELD_REF,

  /**
   * Calling a static method on the class. Distinct from {@link #STATIC}: the same statement
   * produces both an invoke edge to the method and an initialisation edge to the class.
   */
  STATIC_INVOKE_INIT,

  /** {@code new}, {@code newarray} or {@code newmultiarray} on the class. */
  INSTANTIATION;

  /** Whether this edge runs a class initialiser rather than calling a method. */
  public boolean initialisesAClass() {
    return this == STATIC_FIELD_REF || this == STATIC_INVOKE_INIT || this == INSTANTIATION;
  }
}
