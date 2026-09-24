package demo;

class Init {
  static int counter = next();
  static final int CONSTANT = 7;
  int field = next();

  static {
    counter++;
  }

  {
    field++;
  }

  Init() {
    super();
    field = 1;
  }

  Init(int x) {
    this();
    field = x;
  }

  static int next() {
    return 1;
  }
}

class Implicit {
  int y = 2;

  Implicit(int v) {
    y = v;
  }
}
