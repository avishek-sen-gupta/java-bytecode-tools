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
}
