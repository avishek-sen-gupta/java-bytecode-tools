package demo;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

interface Shape {
  double area();

  default String name() {
    return "shape";
  }
}

class Square implements Shape {
  public double area() {
    return 1;
  }
}

class Circle implements Shape {
  public double area() {
    return 2;
  }

  public String name() {
    return "circle";
  }
}

abstract class Animal {
  abstract String sound();

  String greet() {
    return sound();
  }
}

class Dog extends Animal {
  String sound() {
    return "woof";
  }
}

final class Leaf {
  void f() {}
}

class Box implements Iterable<String>, AutoCloseable {
  public Iterator<String> iterator() {
    return List.<String>of().iterator();
  }

  public void close() {}
}

class Calls {
  static void s(int x) {}

  static void s(long x) {}

  void v(String... xs) {}

  private void p() {}

  double shapes(Shape sh) {
    return sh.area();
  }

  String names(Shape sh) {
    return sh.name();
  }

  <T extends Shape> double bounded(T t) {
    return t.area();
  }

  void overloads() {
    s(1);
    s(1L);
    v("a", "b");
    p();
  }

  void leaf(Leaf l) {
    l.f();
  }

  void library(List<String> xs) {
    xs.add("a");
  }

  void iter(Iterable<String> it) {
    it.iterator();
  }

  void creation() {
    new ArrayList<String>();
    new Square();
  }

  void deferred(List<String> xs) {
    xs.forEach(x -> s(1));
    xs.forEach(System.out::println);
  }

  void loop(Box b) {
    for (String s : b) {}
  }

  void resource() {
    try (Box b = new Box()) {}
  }

  <T extends Object & Iterable<String>> void boundedLoop(T t) {
    for (String s : t) {}
  }

  <R extends Object & AutoCloseable> void boundedResource(R r) throws Exception {
    try (r) {}
  }

  void io() throws java.io.IOException {}

  void callsIo() throws java.io.IOException {
    io();
  }
}

class Sub extends Calls {
  double shapes(Shape sh) {
    return super.shapes(sh);
  }
}
