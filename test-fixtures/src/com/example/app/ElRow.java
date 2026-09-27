package com.example.app;

/** Row type reached only through ElFixtureBase's type variable. */
public class ElRow {

  public String getLabel() {
    return "label";
  }

  /** Returns void, and is bound behind an index -- the bracket-classification case. */
  public void delete() {
    new ElSink().consume();
  }
}
