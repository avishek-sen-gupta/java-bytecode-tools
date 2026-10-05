package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.Map;

/**
 * @param dispatchConfidence set only when this node was reached across a polymorphic dispatch call
 *     resolved by receiver-type tracing: {@code "confirmed"} when the receiver's concrete type was
 *     traced to exactly the implementors kept, {@code "possible"} when some branch of that trace
 *     was unresolved and every original candidate was conservatively kept instead. Absent for every
 *     node reached the ordinary way.
 * @param constant the statement's value operand, verbatim from the producer's AST, when it is a
 *     literal ({@code {"kind": "string_constant", "value": "PGM0042"}}): the walk has reached where
 *     the value was written down. Absent otherwise.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record SliceNode(
    String method,
    String stmtId,
    String stmt,
    @JsonProperty("local_var") String localVar,
    int line,
    String kind,
    @JsonProperty("dispatch_confidence") String dispatchConfidence,
    Map<String, Object> constant) {

  public SliceNode(
      String method, String stmtId, String stmt, String localVar, int line, String kind) {
    this(method, stmtId, stmt, localVar, line, kind, null, null);
  }
}
