package tools.bytecode.agent.fixtures;

/**
 * Fixture for {@code SwitchInstrumentationTest}. Loaded as raw bytes off the test classpath,
 * instrumented in-process, then invoked reflectively — never referenced by type from the test, so
 * the parent classloader never loads an uninstrumented copy.
 *
 * <p>The source line of each {@code switch} keyword is asserted by the test (see {@code
 * DENSE_SWITCH_LINE} / {@code SPARSE_SWITCH_LINE}). Adding or removing lines above them means
 * updating those constants.
 */
public class SwitchFixture {

  /** Contiguous case labels 1..3 — javac emits TABLESWITCH with min=1, max=3. */
  public int dense(int k) {
    switch (k) {
      case 1:
        return 11;
      case 2:
        return 22;
      case 3:
        return 33;
      default:
        return -1;
    }
  }

  /** Sparse case labels — javac emits LOOKUPSWITCH with keys 5, 500, 50000. */
  public int sparse(int k) {
    switch (k) {
      case 5:
        return 55;
      case 500:
        return 5500;
      case 50000:
        return 555;
      default:
        return -1;
    }
  }
}
