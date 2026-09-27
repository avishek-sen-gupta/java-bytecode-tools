package org.mojo.tools.bytecode.el;

/**
 * Reflection first, the class file when reflection cannot answer.
 *
 * <p>The whole fallback decision lives here, so nothing else has to know that two ways of asking
 * exist. A LinkageError means the JVM refused the member list: an Error rather than an Exception,
 * so it passes through any catch that was written for exceptions.
 */
public final class RescuingType implements TypeModel {

  private final TypeModel primary;
  private final TypeModel fallback;
  private boolean rescued = false;

  private RescuingType(TypeModel primary, TypeModel fallback) {
    this.primary = primary;
    this.fallback = fallback;
  }

  public static TypeModel of(TypeModel primary, TypeModel fallback) {
    return new RescuingType(primary, fallback);
  }

  @Override
  public String name() {
    return primary.name();
  }

  @Override
  public ResolvedMember member(String property) {
    try {
      return primary.member(property);
    } catch (LinkageError e) {
      rescued = true;
      return fallback.member(property);
    }
  }

  /**
   * Once the fallback has been needed, this type is only as complete as the class files behind it.
   * The primary claims completeness because reflection normally sees everything -- but it could not
   * look, so the pair must not claim it did.
   */
  @Override
  public boolean complete() {
    return rescued ? fallback.complete() : primary.complete();
  }
}
