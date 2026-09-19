package com.example.app;

public class BwDiamond implements BwLeftIface, BwRightIface {
  @Override
  public String top() {
    return new BwSink().record("diamond");
  }
}
