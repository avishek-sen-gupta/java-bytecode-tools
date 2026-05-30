package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;

public record IntraTrace(
    @JsonProperty("class") String className, int fromLine, int toLine, List<MethodTrace> traces) {}
