package org.mojo.tools.bytecode;

import java.util.List;
import org.mojo.tools.bytecode.output.SourceLine;
import org.mojo.tools.bytecode.output.StmtDetail;

record CallFrame(
    String className,
    String methodName,
    String methodSignature,
    int entryLine,
    int exitLine,
    List<SourceLine> sourceTrace,
    List<StmtDetail> stmtDetails) {}
