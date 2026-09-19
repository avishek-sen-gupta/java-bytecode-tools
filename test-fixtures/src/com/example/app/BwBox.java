package com.example.app;

public interface BwBox<T> {
  T unwrap(T boxed);
}
