package com.example.app;

/**
 * Fixture for reaching conditions tests.
 * Methods designed with known CFG shapes and field access patterns.
 */
public class ReachingConditionsFixture {

  private OrderRepository repo;

  /**
   * Diamond CFG: two paths converge at println (the sink).
   *
   * <p>Path 1: x > 0 is true → msg = "positive" → println
   *
   * <p>Path 2: x > 0 is false → msg = "non-positive" → println
   */
  public void branchThenSink(int x) {
    String msg;
    if (x > 0) {
      msg = "positive";
    } else {
      msg = "non-positive";
    }
    System.out.println(msg);
  }

  /**
   * Field dereference: accessing this.repo before calling findById means repo must be non-null.
   */
  public String fieldAccess(int id) {
    return repo.findById(id);
  }
}
