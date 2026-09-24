package org.mojo.tools.sourcecfg.cfg;

/** Why control is passing through a copy of a finally block; NONE for every other node. */
public enum Continuation {
  NONE,
  NORMAL,
  RETURN,
  BREAK,
  CONTINUE,
  YIELD,
  EXCEPTION
}
