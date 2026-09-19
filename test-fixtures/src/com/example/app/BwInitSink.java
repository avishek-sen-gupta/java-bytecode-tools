package com.example.app;

/**
 * The target of the static-initialiser fixtures. Deliberately separate from {@link BwSink} so that
 * adding trigger cases does not disturb the exact caller sets other tests assert on the main sink.
 */
public class BwInitSink {

  public String mark(String tag) {
    return "init-sink:" + tag;
  }
}
