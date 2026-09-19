package com.example.app;

public class BwStringBox implements BwBox<String> {
  @Override
  public String unwrap(String boxed) {
    return new BwSink().record(boxed);
  }
}
