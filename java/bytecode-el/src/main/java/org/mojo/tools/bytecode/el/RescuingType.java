package org.mojo.tools.bytecode.el;

/**
 * Reflection first, the class file when reflection cannot answer.
 *
 * <p>The whole fallback decision lives here, so nothing else has to know that two ways of asking
 * exist. Two throwables mean the same thing. A LinkageError is the JVM refusing the member list,
 * and it is an Error rather than an Exception, so it passes through any catch written for
 * exceptions. A TypeNotPresentException is the same refusal reached through a generic signature:
 * erasure lets the method itself link, so {@code List<SomeDto> getRows()} with the DTO jar absent
 * throws only when the signature is read -- the commonest incomplete-classpath shape of all.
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
    } catch (LinkageError | TypeNotPresentException e) {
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
