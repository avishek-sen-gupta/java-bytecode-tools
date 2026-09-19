package org.mojo.tools.bytecode.cli;

/**
 * One {@code --from} argument, parsed. Self-contained so the option can repeat: the class, the
 * method and the line all travel in a single string instead of across three options that cannot
 * sensibly be given twice.
 *
 * <p>Three forms, decided in this order:
 *
 * <ul>
 *   <li>{@code <C: R m(A)>} — an exact signature, passed through untouched. Decided FIRST, by the
 *       leading angle bracket, because a signature contains colons of its own and {@code int)>}
 *       would otherwise be picked apart looking for a line number.
 *   <li>{@code C#m} — a class and a method name. Ambiguous when the class overloads {@code m},
 *       which the resolver reports rather than guessing.
 *   <li>{@code C:42} — a class and any line inside the method wanted.
 * </ul>
 *
 * <p>A bare class name is NOT a form here. It is what {@code --class} is for, and accepting it in
 * both places would mean one option silently doing the other's job.
 */
final class RootSpec {

  enum Form {
    SIGNATURE,
    CLASS_AND_METHOD,
    CLASS_AND_LINE
  }

  private static final char METHOD_SEPARATOR = '#';
  private static final char LINE_SEPARATOR = ':';
  private static final String SIGNATURE_PREFIX = "<";

  private final Form form;
  private final String signature;
  private final String className;
  private final String methodName;
  private final int line;

  private RootSpec(Form form, String signature, String className, String methodName, int line) {
    this.form = form;
    this.signature = signature;
    this.className = className;
    this.methodName = methodName;
    this.line = line;
  }

  static RootSpec parse(String spec) {
    if (spec.startsWith(SIGNATURE_PREFIX)) {
      return new RootSpec(Form.SIGNATURE, spec, "", "", 0);
    }

    int hash = spec.indexOf(METHOD_SEPARATOR);
    if (hash >= 0) {
      String className = spec.substring(0, hash);
      String methodName = spec.substring(hash + 1);
      if (className.isEmpty() || methodName.isEmpty()) throw malformed(spec);
      return new RootSpec(Form.CLASS_AND_METHOD, "", className, methodName, 0);
    }

    int colon = spec.lastIndexOf(LINE_SEPARATOR);
    if (colon >= 0) {
      String className = spec.substring(0, colon);
      String lineText = spec.substring(colon + 1);
      if (className.isEmpty() || !isPositiveInteger(lineText)) throw malformed(spec);
      return new RootSpec(Form.CLASS_AND_LINE, "", className, "", Integer.parseInt(lineText));
    }

    throw malformed(spec);
  }

  private static boolean isPositiveInteger(String text) {
    return !text.isEmpty() && text.chars().allMatch(Character::isDigit);
  }

  private static IllegalArgumentException malformed(String spec) {
    return new IllegalArgumentException(
        "'"
            + spec
            + "' names no method. Write one of '<C: R m(A)>', 'C#methodName' or 'C:lineNumber'."
            + " For every method of a class, use --class instead.");
  }

  Form form() {
    return form;
  }

  String signature() {
    return signature;
  }

  String className() {
    return className;
  }

  String methodName() {
    return methodName;
  }

  int line() {
    return line;
  }
}
