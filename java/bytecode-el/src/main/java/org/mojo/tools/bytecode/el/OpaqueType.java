package org.mojo.tools.bytecode.el;

/**
 * A type nothing can be asked about: a bean with no readable class file, or a return type that
 * cannot be named. Never complete, so a chain continuing through it reports that the hierarchy was
 * not fully visible rather than that a member is missing.
 */
public final class OpaqueType implements TypeModel {

  public static final TypeModel UNKNOWN = new OpaqueType("");

  private final String name;

  private OpaqueType(String name) {
    this.name = name;
  }

  public static TypeModel named(String name) {
    return new OpaqueType(name);
  }

  @Override
  public String name() {
    return name;
  }

  @Override
  public ResolvedMember member(String property) {
    return ResolvedMember.NONE;
  }

  @Override
  public boolean complete() {
    return false;
  }
}
