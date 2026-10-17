package com.example.app;

/** Two named threads, run one after the other, each throwing two frames down and recovering. */
public class ThreadedUnwindDemo {

  static int failures;

  public static void main(String[] args) throws InterruptedException {
    Thread first = new Thread(ThreadedUnwindDemo::work, "first");
    first.start();
    first.join();
    Thread second = new Thread(ThreadedUnwindDemo::work, "second");
    second.start();
    second.join();
  }

  static void work() {
    try {
      middle();
    } catch (IllegalStateException e) {
      failures++;
    }
    recover();
  }

  static void middle() {
    bottom();
  }

  static void bottom() {
    throw new IllegalStateException("boom");
  }

  static void recover() {}
}
