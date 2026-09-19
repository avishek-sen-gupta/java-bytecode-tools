package com.example.app;

public interface BwGreeter {
  default String greet() {
    return new BwSink().record("greet");
  }
}
