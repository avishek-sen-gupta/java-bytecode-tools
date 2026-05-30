package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record SourceLine(
    int line, @JsonInclude(JsonInclude.Include.NON_EMPTY) List<String> calls, String branch) {}
