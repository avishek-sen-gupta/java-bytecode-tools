package com.example.app;

/** Reaches the sink only by calling a static method, which runs the declaring class's initialiser. */
public class BwInitByStaticCall {

  public String go() {
    return BwInitBase.helper();
  }
}
