package demo;

import java.util.*;

public class Stress {
  interface Shape { double area(); }
  static class Sq implements Shape { public double area() { return 1; } }
  static class Circ implements Shape { public double area() { return helper(3.0); } }
  static abstract class Base { void hook() {} abstract void run(); }
  static class Impl extends Base { void run() { hook(); } }

  static double helper(double r) { return r * r; }
  static void log(String s) {}
  static void log(int i) {}

  public int go(List<String> xs, Shape s, String mode, int[] arr) {
    int total = 0;
    outer:
    for (String x : xs) {
      if (x != null && x.length() > 2 || x.isEmpty()) {
        continue outer;
      }
      switch (mode) {
        case "a": total += 1; break;
        case "b": total += 2;
        default: total += 3;
      }
    }
    try {
      total += (int) s.area();
      log(total > 3 ? "big" : "small");
    } catch (IllegalStateException | IllegalArgumentException e) {
      log(-1);
    } finally {
      log(0);
    }
    Runnable r = () -> log("lambda");
    xs.forEach(v -> log(v));
    new Base() { void run() { log("anon"); } }.run();
    new Impl().run();
    int k = switch (mode) { case "x" -> 1; default -> { yield helper(2) > 1 ? 2 : 3; } };
    assert total >= 0 : "neg";
    while (total > 100) total /= 2;
    return total + k + arr.length;
  }
}
