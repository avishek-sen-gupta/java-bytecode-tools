package demo;

import java.io.IOException;
import java.io.StringReader;

class Tries {
  static void a() {}

  static void b() {}

  static void c() {}

  static void io() throws IOException {}

  void typed() {
    try {
      io();
    } catch (IOException e) {
      b();
    } catch (IllegalStateException e) {
      c();
    }
  }

  int finallyPaths(int x) {
    try {
      if (x > 0) {
        return 1;
      }
      a();
    } finally {
      c();
    }
    return 2;
  }

  void loopFinally(int x) {
    while (x > 0) {
      try {
        if (x == 5) {
          break;
        }
        x--;
      } finally {
        c();
      }
    }
  }

  int alwaysReturns() {
    try {
      return 1;
    } finally {
      c();
    }
  }

  int swallowed() {
    try {
      try {
        throw new IllegalStateException();
      } finally {
        return 1;
      }
    } finally {
      c();
    }
  }

  void resources() {
    try (StringReader r = new StringReader("x")) {
      a();
    } catch (IllegalStateException | IllegalArgumentException e) {
      b();
    }
  }
}
