package org.mojo.tools.bytecode.cli.output;

import com.fasterxml.jackson.annotation.JsonInclude;

@JsonInclude(JsonInclude.Include.NON_NULL)
public record CallEntry(int line, int col, String name, ResolvedCall resolved) {}
