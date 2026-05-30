package org.mojo.tools.bytecode.output;

import java.util.List;

public record TracePath(
    int stmtCount,
    int sourceLineCount,
    List<SourceLine> sourceTrace,
    List<StmtDetail> stmtDetails) {}
