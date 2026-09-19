package com.example.app;

/** Reaches the sink only by instantiating a subclass, which runs the superclass's initialiser. */
public class BwInitByNew {

  public Object go() {
    return new BwInitDerived();
  }
}
