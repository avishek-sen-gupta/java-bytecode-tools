package tools.bytecode.agent.fixtures;

/**
 * Instrumented subclass. Loaded as raw bytes and transformed in-process; HookBase is resolved
 * through the parent loader and stays untouched, mirroring a base class outside the traced prefix.
 *
 * <p>{@code viaBaseType} qualifies the call with a variable typed as the base, so javac is obliged
 * to emit {@code HookBase} as the instruction's owner. {@code viaImplicitThis} leaves the call
 * unqualified; which owner javac picks there is a compiler detail the test pins rather than assumes.
 */
public class HookFixture extends HookBase {

  public String viaBaseType(int id, String label, long size) {
    HookBase base = this;
    return base.record(id, label, size);
  }

  public String viaImplicitThis(int id, String label, long size) {
    return record(id, label, size);
  }

  /** Two calls on one source line — the case caller→callee inference cannot order. */
  public String nested(int id, String label, long size) {
    return record(id, record(id, label, size), size);
  }

  /** A one-line if whose arm contains no call — the case line steps alone cannot resolve. */
  public int oneLineIf(int n) {
    int total = 0;
    if (n > 0) {
      total = total + n;
    }
    return total;
  }

  /** A ternary: both arms live inside the condition's own line range, not at a line boundary. */
  public String ternary(int n) {
    String r = n > 0 ? "pos" : "neg";
    return r;
  }

  /** Two conditions on one line: only a per-branch ordinal can tell their branches apart. */
  public int nestedOneLine(int k) {
    if (k > 0) { if (k > 10) { return 100; } else { return 5; } }
    return 0;
  }
}
