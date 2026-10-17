package tools.bytecode.agent.fixtures;

/** Constructors that throw before super(...), after it, and one that delegates with this(...). */
public class CtorFixture extends CtorBase {

  public CtorFixture(int v) {
    super(checked(v));
    if (v == 0) {
      throw new IllegalStateException("after super");
    }
  }

  public CtorFixture() {
    this(5);
  }

  static int checked(int v) {
    if (v < 0) {
      throw new IllegalArgumentException("before super");
    }
    return v;
  }
}
