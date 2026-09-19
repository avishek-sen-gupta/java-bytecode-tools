package com.example.app;

/** A default method reachable only as a direct interface of BwTagSub. */
public interface BwDefaultTag {
  default String tag() {
    return "default-tag";
  }
}
