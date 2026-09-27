package com.example.app;

import java.util.List;

/** Fixture for call-site identity: same-line repeats, and one line spanning several blocks. */
public class CallSiteFixture {

  /** Instance fields so the no-arg JSF action method can invoke trim() twice on one line. */
  public String a = " hello ";
  public String b = " world ";

  /**
   * No-arg JSF action method: two invokes of trim() on ONE source line.
   * ElPrecompute can resolve this as an action; the call graph walk then finds BOTH trim edges.
   */
  public String sameLineTwiceAction() {
    return trim(a) + trim(b);   // two calls to trim() on one line
  }

  /** Two invokes of the SAME callee on ONE line. Must yield TWO children. */
  public String sameLineTwice(String a, String b) {
    return trim(a) + trim(b);   // two calls to trim() on one line
  }

  /** A for-each header: iterator(), hasNext(), next() all on one line, in DIFFERENT blocks. */
  public int forEachHeader(List<String> items) {
    int n = 0;
    for (String s : items) {    // several invokes, one line, several blocks
      n += s.length();
    }
    return n;
  }

  private String trim(String s) {
    return s.trim();
  }
}
