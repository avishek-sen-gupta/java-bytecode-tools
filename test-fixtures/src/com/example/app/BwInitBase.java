package com.example.app;

/** Its static initialiser reaches the sink, so anything that initialises it is a caller. */
public class BwInitBase {

  static final String STAMP = new BwInitSink().mark("base");

  public static String helper() {
    return STAMP;
  }
}
