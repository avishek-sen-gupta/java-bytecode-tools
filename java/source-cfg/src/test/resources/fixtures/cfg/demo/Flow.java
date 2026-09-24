package demo;

import java.util.List;

class Flow {
  static void a() {}

  static void b() {}

  static void c() {}

  void straight() {
    a();
    b();
  }

  void ifElse(int x) {
    if (x > 0) {
      a();
    } else {
      b();
    }
    c();
  }

  void ifNoElse(int x) {
    if (x > 0 && x < 9) {
      a();
    }
    c();
  }

  void whileLoop(int x) {
    while (x > 0) {
      x--;
    }
    c();
  }

  void doWhile(int x) {
    do {
      x--;
    } while (x > 0);
    c();
  }

  void emptyDo(int x) {
    do {} while (x-- > 0);
  }

  void forLoop() {
    int i;
    for (i = 0; i < 3; i++) {
      a();
    }
    c();
  }

  void forEver() {
    for (;;) {
      a();
    }
  }

  void forEach(List<String> xs) {
    for (String s : xs) {
      a();
    }
    c();
  }

  void labelled(int[][] m) {
    outer:
    for (int[] row : m) {
      for (int v : row) {
        if (v < 0) {
          continue outer;
        }
        if (v == 0) {
          break outer;
        }
        a();
      }
    }
    c();
  }

  void labelledBlock(int x) {
    blk:
    {
      if (x > 0) {
        break blk;
      }
      a();
    }
    c();
  }

  int early(int x) {
    if (x > 0) {
      return 1;
    }
    a();
    return 2;
  }

  void sync(Object lock) {
    synchronized (lock) {
      a();
    }
  }

  void asserts(int x) {
    assert x > 0 : "neg";
    a();
  }

  void localClass() {
    class Local {
      void m() {}
    }
    a();
  }
}
