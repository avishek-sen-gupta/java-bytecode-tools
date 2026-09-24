package demo;

interface Shape { double area(); }
class Square implements Shape { public double area() { return side(); } double side() { return 1; } }
class Circle implements Shape { public double area() { return 3; } }
class App {
  double total(Shape s) {
    return s.area() + Math.abs(-1);
  }

  int fact(int n) {
    return n <= 1 ? 1 : n * fact(n - 1);
  }
}
