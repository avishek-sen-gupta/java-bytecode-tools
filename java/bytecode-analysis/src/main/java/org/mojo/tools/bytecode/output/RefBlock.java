package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.List;

@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record RefBlock(
    String id,
    String methodSignature,
    @JsonProperty("class") String className,
    String method,
    List<CfgBlockStmt> stmts)
    implements CfgBlockLike {
  @JsonProperty("kind")
  public String kind() {
    return "drilldown";
  }
}
