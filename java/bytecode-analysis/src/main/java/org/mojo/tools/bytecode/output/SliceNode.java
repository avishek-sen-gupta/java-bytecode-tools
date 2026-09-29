package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;

/**
 * @param dispatchConfidence set only when this node was reached across a polymorphic dispatch call
 *     resolved by receiver-type tracing: {@code "confirmed"} when the receiver's concrete type was
 *     traced to exactly the implementors kept, {@code "possible"} when some branch of that trace
 *     was unresolved and every original candidate was conservatively kept instead. Absent for every
 *     node reached the ordinary way.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record SliceNode(
    String method,
    String stmtId,
    String stmt,
    @JsonProperty("local_var") String localVar,
    int line,
    String kind,
    @JsonProperty("dispatch_confidence") String dispatchConfidence) {

  public SliceNode(
      String method, String stmtId, String stmt, String localVar, int line, String kind) {
    this(method, stmtId, stmt, localVar, line, kind, null);
  }
}
