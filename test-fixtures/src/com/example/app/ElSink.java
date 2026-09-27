package com.example.app;

/** Traversal target: reached only by walking the call graph from an EL-bound action. */
public class ElSink {

  public void consume() {
    System.out.print("");
  }
}
