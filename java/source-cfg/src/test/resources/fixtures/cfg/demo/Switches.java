package demo;

class Switches {
  static void a() {}

  static void b() {}

  static void c() {}

  void colon(String mode) {
    switch (mode) {
      case "a":
        a();
        break;
      case "b":
        b();
      default:
        c();
    }
  }

  void arrowNoDefault(int x) {
    switch (x) {
      case 1 -> a();
      case 2, 3 -> b();
    }
    c();
  }

  void guarded(Object o) {
    switch (o) {
      case String s when s.isEmpty() -> a();
      case String s -> b();
      default -> c();
    }
  }

  int expression(int x) {
    int k = switch (x) {
      case 1 -> 10;
      default -> {
        a();
        yield 20;
      }
    };
    return k;
  }
}
