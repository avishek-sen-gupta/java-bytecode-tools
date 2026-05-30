package org.mojo.tools.bytecode.artifact;

import java.util.List;

/** Parses Soot-style method signatures to extract erased type information. */
public final class SootSignatureParser {

  private SootSignatureParser() {}

  /**
   * Extracts the erased parameter type names from a Soot method signature.
   *
   * <p>Format: {@code <className: returnType methodName(param1, param2, ...)>}
   *
   * @param sig the Soot method signature
   * @return list of erased parameter type names
   */
  public static List<String> erasedParamTypes(String sig) {
    int openParen = sig.indexOf('(');
    int closeParen = sig.indexOf(')');
    if (openParen < 0 || closeParen < 0 || closeParen <= openParen + 1) {
      return List.of();
    }
    String paramStr = sig.substring(openParen + 1, closeParen).trim();
    if (paramStr.isEmpty()) {
      return List.of();
    }
    return List.of(paramStr.split(",\\s*"));
  }

  /**
   * Extracts the erased return type name from a Soot method signature.
   *
   * <p>Format: {@code <className: returnType methodName(...)>}
   *
   * @param sig the Soot method signature
   * @return the erased return type name
   */
  public static String erasedReturnType(String sig) {
    int colonSpace = sig.indexOf(": ");
    int openParen = sig.indexOf('(');
    if (colonSpace < 0 || openParen < 0) {
      return "void";
    }
    String afterColon = sig.substring(colonSpace + 2, openParen).trim();
    int lastSpace = afterColon.lastIndexOf(' ');
    if (lastSpace < 0) {
      return "void";
    }
    return afterColon.substring(0, lastSpace).trim();
  }
}
