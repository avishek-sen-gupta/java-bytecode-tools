package com.example.app;

import java.util.ArrayList;
import java.util.List;

/**
 * Base class for the EL fixture. Declares the action and the collection getter, so the Soot
 * signatures for both are ElFixtureBase's, not the subclass's.
 */
public class ElFixtureBase<T> {

  private final List<T> rows = new ArrayList<>();

  /** Declared HERE, not on the subclass: looked up under ElFixture this never matched. */
  public void inheritedAction() {
    new ElSink().consume();
  }

  public List<T> getRows() {
    return rows;
  }

  /** An attribute bag: Map<String,Object> has no useful value type, but getAttrs() is still real. */
  public java.util.Map<String, Object> getAttrs() {
    return new java.util.HashMap<>();
  }

  /** Bound as an EL 2.2 invocation with arguments: #{bean.remove(1)}. */
  public String remove(int id) {
    new ElSink().consume();
    return "removed";
  }
}
