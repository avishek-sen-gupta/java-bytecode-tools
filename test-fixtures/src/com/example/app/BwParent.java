package com.example.app;

public class BwParent {
  public String run2() {
    return new BwSink().record("parent");
  }
}
