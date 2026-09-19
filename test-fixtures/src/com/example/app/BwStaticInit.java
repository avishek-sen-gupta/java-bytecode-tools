package com.example.app;

/**
 * A static initialiser on a path to the sink. Edges OUT of a {@code <clinit>} body are ordinary
 * invoke expressions and are indexed like any other, so this class must appear as a CALLER in a
 * backward slice aimed at the sink. Only edges INTO a {@code <clinit>} are beyond the resolver.
 */
public class BwStaticInit {

  private static final String STAMP;

  static {
    STAMP = new BwSink().record("static-init");
  }

  public String read() {
    return STAMP;
  }
}
