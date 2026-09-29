package org.mojo.tools.bytecode.artifact;

import java.util.List;
import java.util.stream.Collectors;
import sootup.core.signatures.MethodSignature;
import sootup.core.types.Type;
import sootup.java.core.JavaIdentifierFactory;

/**
 * Reads erased type information out of a Soot method signature.
 *
 * <p>Delegates to SootUp's own signature parser, which is the authority on the format it emits.
 * This class previously did the job with {@code indexOf}, {@code substring} and {@code
 * split(",\\s*")} -- ad hoc string surgery against a format it did not define, and the same class
 * of brittleness that truncated a string literal containing a comma elsewhere in this codebase.
 *
 * <p>Leniency on malformed input is deliberate and pinned by {@code SootSignatureParserTest}: a
 * signature this cannot read must not abort artifact construction, so the documented empty/void
 * defaults are returned. That is a contract at a boundary, not a guard hiding a defect -- every one
 * of the 137 distinct signatures the fixture corpus produces parses.
 */
public final class SootSignatureParser {

  private SootSignatureParser() {}

  private static final String VOID = "void";

  /**
   * The erased parameter type names, in declaration order. Empty when the signature cannot be read.
   */
  public static List<String> erasedParamTypes(String sig) {
    MethodSignature parsed = parse(sig);
    if (parsed == null) return List.of();
    return parsed.getParameterTypes().stream().map(Type::toString).toList();
  }

  /** The erased return type name, or {@code void} when the signature cannot be read. */
  public static String erasedReturnType(String sig) {
    MethodSignature parsed = parse(sig);
    return parsed == null ? VOID : parsed.getType().toString();
  }

  /**
   * The method name and erased parameter types, without the return type -- {@code findById(int)}.
   *
   * <p>Callers match a call site to a callee on this value, so every caller must build it through
   * here. An unreadable signature comes back unchanged and matches only itself.
   */
  public static String subSignature(String sig) {
    MethodSignature parsed = parse(sig);
    if (parsed == null) return sig;
    return parsed.getParameterTypes().stream()
        .map(Type::toString)
        .collect(Collectors.joining(",", parsed.getName() + "(", ")"));
  }

  /**
   * The fully-qualified declaring class, or "" when the signature cannot be read.
   *
   * <p>Callers that need an unreadable signature echoed back rather than blanked wrap this; the
   * three callers in this codebase all want a blank, an empty Optional, or a filtered verdict.
   */
  public static String declaringClass(String sig) {
    MethodSignature parsed = parse(sig);
    return parsed == null ? "" : parsed.getDeclClassType().getFullyQualifiedName();
  }

  /** The method name, {@code <init>} included, or "" when the signature cannot be read. */
  public static String methodName(String sig) {
    MethodSignature parsed = parse(sig);
    return parsed == null ? "" : parsed.getName();
  }

  private static MethodSignature parse(String sig) {
    try {
      return JavaIdentifierFactory.getInstance().parseMethodSignature(sig);
    } catch (RuntimeException unreadable) {
      return null;
    }
  }
}
