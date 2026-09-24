package org.mojo.tools.sourcecfg.cfg;

/**
 * What an edge means. Flow edges (within a method) use the first eight; CALL and RETURN link a call
 * site to a callee and back.
 */
public enum EdgeCategory {
  SEQUENTIAL,
  TRUE,
  FALSE,
  NEXT,
  CASE,
  DEFAULT,
  EXCEPTION,
  THROW,
  CALL,
  RETURN
}
