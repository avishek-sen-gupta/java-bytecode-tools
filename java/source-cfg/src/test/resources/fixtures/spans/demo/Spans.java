package demo;

class Spans {
  @Deprecated
  int loop(int n) throws Exception {
    for (int i = 0; i < n; i++) {
      n--;
    }
    try {
      n++;
    } finally {
      n--;
    }
    return n;
  }
}
