package tools.bytecode.agent;

/** Simple class used as an ASM instrumentation target in tests. */
public class TargetFixture {

  public int compute(int x) {
    int a = x + 1;
    int b = a * 2;
    return b;
  }
}
