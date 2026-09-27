package org.mojo.tools.bytecode.el;

/**
 * Everything one chain step needs about a member, resolved in a single lookup.
 *
 * <p>Resolved once and carried, rather than looked up again per field: the walk used to re-derive
 * the same method to ask it a second question.
 */
public record ResolvedMember(
    String declaringClass,
    String name,
    String returnTypeName,
    TypeModel returnType,
    String elementTypeName,
    TypeModel elementType) {

  public static final ResolvedMember NONE =
      new ResolvedMember("", "", "", OpaqueType.UNKNOWN, "", OpaqueType.UNKNOWN);

  public boolean present() {
    return !name.isEmpty();
  }
}
