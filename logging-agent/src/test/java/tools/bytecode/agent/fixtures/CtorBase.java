package tools.bytecode.agent.fixtures;

/** The un-instrumented superclass whose constructor takes the checked argument. */
public class CtorBase {

  protected final int value;

  public CtorBase(int value) {
    this.value = value;
  }
}
