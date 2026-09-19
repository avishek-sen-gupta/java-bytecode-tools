package com.example.app;

/** Call sites whose declared type reaches its target through neither the exact key nor a subtype. */
public class BwIndirectCaller {

  public String viaInterface(BwRunnableIface runnable) {
    return runnable.task();
  }

  public String viaDefaultingSubclass(BwTagBase tagged) {
    return tagged.tag();
  }
}
