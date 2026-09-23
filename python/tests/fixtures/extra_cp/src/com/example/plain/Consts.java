package com.example.plain;

import java.util.function.Supplier;

public class Consts {
  static final long BIG = 1234567890123L;
  static final double RATIO = 2.5;
  static final float SCALE = 1.5f;
  static final int LIMIT = 100000;
  static final String NAME = "text";

  static Supplier<Object> make() {
    return () -> new com.example.deep.Deep();
  }

  static String label(int n) {
    return "n=" + n;
  }
}
