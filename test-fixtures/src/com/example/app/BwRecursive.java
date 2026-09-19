package com.example.app;

public class BwRecursive {
  public String loop(int depth) {
    return depth <= 0 ? new BwSink().record("recursive") : loop(depth - 1);
  }
}
