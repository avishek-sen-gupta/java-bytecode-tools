package com.example.app;

/** A class method that shadows BwDefaultTag.tag() for its own subclasses. */
public class BwTagBase {
  public String tag() {
    return "base-tag";
  }
}
