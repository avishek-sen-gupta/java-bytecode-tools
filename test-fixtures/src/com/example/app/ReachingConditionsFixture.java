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

  /**
   * Ternary-merged field base, one operand per source line: both branches load repo into the
   * same synthetic $stack slot before the invoke, in blocks distinct from (and on earlier lines
   * than) the invoke block. A slice window covering only the invoke's line keeps just the invoke
   * block, dropping both branch blocks that define the $stack base — resolving it requires the
   * sidecar's full-method stack index.
   */
  public String ternaryFieldAccess(int id, boolean flag) {
    return (flag
            ? repo
            : repo)
        .findById(id);
  }

  /**
   * Short-circuit AND: each operand-check block after the first has only one explicit labeled
   * outgoing edge (the false/jump path to the else block). The true path is a fall-through
   * with no separate labeled edge in the bytecode CFG.
   */
  public String shortCircuitAnd(String a, String b, String c) {
    if (a != null && b != null && c != null) {
      return a + b + c;
    }
    return "null-input";
  }
}
