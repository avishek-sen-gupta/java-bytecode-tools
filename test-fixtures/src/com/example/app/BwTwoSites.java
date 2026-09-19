package com.example.app;

/**
 * Two call sites to one callee from one method, on two distinct lines, which is what makes
 * call-site ORDER assertable.
 */
public class BwTwoSites {

  public String twice(boolean first) {
    BwSink sink = new BwSink();
    if (first) {
      return sink.record("earlier");
    }
    return sink.record("later");
  }
}
