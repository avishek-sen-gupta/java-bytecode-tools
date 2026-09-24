package demo;

import java.util.List;

public class Sigs {
  public Sigs() {}

  public int plain(int a, String b) {
    return a;
  }

  public void arrays(int[] a, String[][] b) {}

  public void varargs(String... xs) {}

  public <T extends Number> T generic(T t, List<String> xs) {
    return t;
  }

  public class Inner {
    public Inner(int x) {}
  }

  public static class Nested {
    public Nested(long y) {}
  }

  public enum Color {
    RED,
    GREEN;

    Color() {}
  }

  public Runnable anonymous() {
    return new Runnable() {
      public void run() {}
    };
  }

  public Runnable capturing(int n) {
    return new Runnable() {
      public void run() {
        System.out.println(n);
      }
    };
  }

  public static Runnable staticAnonymous() {
    return new Runnable() {
      public void run() {}
    };
  }
}
