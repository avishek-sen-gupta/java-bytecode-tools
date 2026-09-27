package org.mojo.tools.bytecode.el;

/**
 * Why an EL expression could not be resolved. Consumers branch on this rather than parsing the
 * human-readable detail, because the causes differ in what a person can do about them: a dataTable
 * var alias can never be a registered bean, while a missing member means a stale registry.
 *
 * <p>{@link #NONE} is the null object: the walk completed.
 */
public enum UnresolvedReason {
  NONE,
  UNKNOWN_BEAN,
  NO_SUCH_MEMBER,
  PARSE_ERROR,
  NOT_A_VALUE_EXPRESSION,
  UNRESOLVABLE_INDEX,
  NO_MEMBER_REFERENCED,

  /**
   * EL's implicit {@code class} property, whose read method is {@code java.lang.Object.getClass}.
   * The member exists; it is simply never an application method, so this is not a stale registry.
   */
  IMPLICIT_PROPERTY,

  /**
   * An EL 2.2 invocation with arguments, {@code #{bean.save(item)}}. The member exists and the
   * expression is valid; this resolver binds no-arg members only.
   */
  METHOD_WITH_ARGUMENTS;

  public String json() {
    return name().toLowerCase();
  }
}
