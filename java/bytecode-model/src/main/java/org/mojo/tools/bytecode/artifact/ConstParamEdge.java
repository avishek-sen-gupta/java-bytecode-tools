package org.mojo.tools.bytecode.artifact;

/**
 * A compile-time constant passed as an argument, reaching the callee's {@code @parameterN}.
 *
 * <p>Distinct from {@link ParamEdge} because a constant has no reaching definition: the value is
 * written inline at the call site, so the edge starts at the call-site statement rather than at a
 * statement that defines a local. Consumers that assume a PARAM edge's source defines something
 * would misread it.
 *
 * @param value the constant exactly as it appears in the Jimple call site — {@code "PGM0001"} with
 *     its quotes, {@code 1300}, {@code null}, {@code true}
 */
public record ConstParamEdge(String value) implements EdgeInfo {
  @Override
  public String kindName() {
    return "CONST_PARAM";
  }
}
