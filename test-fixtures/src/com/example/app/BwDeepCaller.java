package com.example.app;

public class BwDeepCaller {

  public String outer() {
    return middle();
  }

  public String middle() {
    return new BwLeaf().run();
  }
}
