package org.mojo.tools.sourcecfg.cfg;

/**
 * An edge's category, and its detail: the case labels for CASE ({@code 2, 3}), the exception type
 * for EXCEPTION ({@code java.io.IOException}), empty otherwise.
 */
public record EdgeLabel(EdgeCategory category, String detail) {
  private static final String NO_DETAIL = "";

  public static final EdgeLabel SEQUENTIAL = new EdgeLabel(EdgeCategory.SEQUENTIAL, NO_DETAIL);
  public static final EdgeLabel TRUE = new EdgeLabel(EdgeCategory.TRUE, NO_DETAIL);
  public static final EdgeLabel FALSE = new EdgeLabel(EdgeCategory.FALSE, NO_DETAIL);
  public static final EdgeLabel NEXT = new EdgeLabel(EdgeCategory.NEXT, NO_DETAIL);
  public static final EdgeLabel DEFAULT = new EdgeLabel(EdgeCategory.DEFAULT, NO_DETAIL);
  public static final EdgeLabel THROW = new EdgeLabel(EdgeCategory.THROW, NO_DETAIL);
  public static final EdgeLabel CALL = new EdgeLabel(EdgeCategory.CALL, NO_DETAIL);
  public static final EdgeLabel RETURN = new EdgeLabel(EdgeCategory.RETURN, NO_DETAIL);
}
