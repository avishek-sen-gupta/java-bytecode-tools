package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import org.mojo.tools.sourcecfg.ResolvedCall;
import org.mojo.tools.sourcecfg.SourceSpan;

public record CfgNode(
    int id,
    NodeKind kind,
    SourceSpan span,
    String text,
    List<ResolvedCall> calls,
    List<String> raises,
    boolean synthetic,
    Continuation continuation) {}
