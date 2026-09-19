package org.mojo.tools.bytecode;

/**
 * How a call site invokes its target, which decides which inverse rules can reach it. {@code
 * JDynamicInvokeExpr} has no member here on purpose: CHA resolves it to nothing, so it is dropped
 * at index time rather than represented and filtered later.
 */
public enum InvokeKind {
  STATIC,
  SPECIAL,
  VIRTUAL,
  INTERFACE
}
