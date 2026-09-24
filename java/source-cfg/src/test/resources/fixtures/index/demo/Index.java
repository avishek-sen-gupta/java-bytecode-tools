package demo;

abstract class Base {
  abstract void run();

  void hook() {}
}

class Over {
  static final int K = 3;
  static int n = 4;
  int f = 1;

  static {
    n++;
  }

  Over() {}

  Over(int v) {
    this();
  }

  void go(int x) {}

  void go(String s) {}
}

class Plain {
  void only() {}
}
