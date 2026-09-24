package org.mojo.tools.sourcecfg;

/** INVOKE, NEW and IMPLICIT calls execute here; REFERENCE names a method run elsewhere. */
public enum CallKind {
  INVOKE,
  NEW,
  IMPLICIT,
  REFERENCE,
  UNRESOLVED
}
