package com.example.app;

/**
 * An interface NOTHING on the classpath implements, as a persistence mapper whose implementation is
 * generated at runtime is. CHA resolves a call on it to the empty set, so without a declared-target
 * call site the invoke leaves no trace in the call graph at all.
 */
public interface BwUnimplemented {
  String persist(String value);
}
