package com.example.app;

/** The target of the backward-slice fixture: everything below reaches one of these. */
public class BwSink {

  public String record(String tag) {
    return "sink:" + tag;
  }

  public static String stat() {
    return "static";
  }

  private String helper() {
    return "helper";
  }

  /**
   * Reaches {@link #helper()} through a same-class private-method call. Under nestmates
   * (Java 11+), javac compiles this as invokevirtual, resolved by JVMS to helper() directly
   * since no subtype can override a private method — so this is a JVirtualInvokeExpr, not a
   * JSpecialInvokeExpr.
   */
  public String viaPrivate() {
    return helper();
  }
}
