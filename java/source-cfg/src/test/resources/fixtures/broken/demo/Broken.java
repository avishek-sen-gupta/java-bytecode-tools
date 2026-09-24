package demo;

class Broken {
  void f() {
    missing();
  }

  void resource() {
    try (Missing m = null) {}
  }

  void stray() {
    break;
  }
}
