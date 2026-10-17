package tools.bytecode.agent.fixtures;

/** Exceptions crossing instrumented frames, caught where thrown, rethrown through finally. */
public class UnwindFixture {

  public int catchesFromTwoFramesDown() {
    try {
      return middle();
    } catch (IllegalStateException e) {
      return -1;
    }
  }

  int middle() {
    return bottom() + 1;
  }

  int bottom() {
    throw new IllegalStateException("boom");
  }

  public int catchesItsOwnThrow(int n) {
    int total = 0;
    try {
      if (n > 0) {
        throw new IllegalArgumentException("local");
      }
    } catch (IllegalArgumentException e) {
      total = 7;
    }
    return total + n;
  }

  public int rethrowsThroughFinally() {
    int[] marker = {0};
    try {
      return bottom();
    } finally {
      marker[0] = 1;
    }
  }

  public void escapes() {
    bottom();
  }
}
