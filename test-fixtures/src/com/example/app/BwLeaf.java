package com.example.app;

public class BwLeaf extends BwMiddle {
  @Override
  public String run() {
    return new BwSink().record("leaf");
  }
}
