package org.mojo.tools.sourcecfg.cfg;

import org.mojo.tools.sourcecfg.CallResolver;
import org.mojo.tools.sourcecfg.Declaration;
import org.mojo.tools.sourcecfg.SourceSpans;

public final class MethodCfgBuilder {
  private final CallResolver resolver;
  private final SourceSpans spans;
  private final ExceptionTypes exceptions;

  public MethodCfgBuilder(CallResolver resolver, SourceSpans spans, ExceptionTypes exceptions) {
    this.resolver = resolver;
    this.spans = spans;
    this.exceptions = exceptions;
  }

  public MethodCfg build(Declaration declaration) {
    return new MethodBuild(resolver, spans, exceptions, declaration).build();
  }
}
