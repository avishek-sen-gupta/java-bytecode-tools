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
  NO_MEMBER_REFERENCED;

  public String json() {
    return name().toLowerCase();
  }
}
