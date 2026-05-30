package org.mojo.tools.bytecode.output;

import com.fasterxml.jackson.annotation.JsonInclude;

// callTarget and branch are null for statements that are neither invocations nor branch conditions
@JsonInclude(JsonInclude.Include.NON_NULL)
public record StmtDetail(
    int line, String jimple, String callTarget, int callArgCount, String branch) {}
