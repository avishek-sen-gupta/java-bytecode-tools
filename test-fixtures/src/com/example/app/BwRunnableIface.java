package com.example.app;

/** Declares task() abstract: an interface call on it resolves through BwTaskImpl to BwTaskBase. */
public interface BwRunnableIface {
  String task();
}
