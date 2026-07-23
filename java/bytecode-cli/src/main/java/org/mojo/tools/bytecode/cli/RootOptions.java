package org.mojo.tools.bytecode.cli;

import org.mojo.tools.bytecode.BytecodeTracer;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

/** The --from/--from-method/--from-line entry-point options, shared by buildcg and cfg-root. */
public class RootOptions {

  @Option(
      names = "--from",
      description =
          "Entry-point class (FQCN). Requires exactly one of --from-method or --from-line."
              + " Optional for buildcg (omit for whole-program); required for cfg-root.")
  String fromClass;

  @Option(
      names = "--from-method",
      description = "Entry-point method name. Requires --from. Exclusive with --from-line.")
  String fromMethod;

  @Option(
      names = "--from-line",
      description =
          "Any source line within the entry-point method. Requires --from."
              + " Exclusive with --from-method.")
  Integer fromLine;

  public boolean isRooted() {
    return fromClass != null && !fromClass.isBlank();
  }

  /** The {@code --from} entry-point class (FQCN). */
  public String fromClass() {
    return fromClass;
  }

  /**
   * The {@code --from-line} value, or {@code 0} when the root was selected via {@code
   * --from-method}.
   */
  public int fromLine() {
    return fromLine != null ? fromLine : 0;
  }

  public void validate() {
    if (!isRooted()) {
      if (fromMethod != null || fromLine != null) {
        throw new IllegalArgumentException("--from-method and --from-line require --from");
      }
      return;
    }
    boolean hasMethod = fromMethod != null && !fromMethod.isBlank();
    boolean hasLine = fromLine != null;
    if (hasMethod == hasLine) {
      throw new IllegalArgumentException(
          "--from requires exactly one of --from-method or --from-line");
    }
  }

  /** Resolve the root to a SootMethod. Only call when {@link #isRooted()}. */
  public SootMethod resolve(BytecodeTracer tracer) {
    return fromMethod != null && !fromMethod.isBlank()
        ? tracer.resolveMethodByName(fromClass, fromMethod)
        : tracer.resolveMethod(fromClass, fromLine);
  }
}
