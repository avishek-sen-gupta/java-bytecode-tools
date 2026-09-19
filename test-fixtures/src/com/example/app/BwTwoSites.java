package com.example.app;

/**
 * Two call sites to one callee from one method, on two distinct lines, which is what makes
 * call-site ORDER assertable. Each call is returned directly: assigning to a local instead makes
 * SootUp attribute BOTH invokes to the line where the locals are read, and then there is no order
 * left to assert.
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
