package com.example.app;

/** Runnable fixture for the trace pipeline: a uniform loop with one anomalous pass. */
public class TraceDemo {
  int total = 0;

  void step(int n) {
    total = total + n;
  }

  void hiccup(int n) {
    total = total - n;
  }

  String prepareStatement(String sql) {
    return sql;
  }

  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i == 37) {
        hiccup(i);
      } else {
        step(i);
      }
    }
    prepareStatement("select 1 from dual");
  }

  public static void main(String[] args) {
    new TraceDemo().run(100);
  }
}
