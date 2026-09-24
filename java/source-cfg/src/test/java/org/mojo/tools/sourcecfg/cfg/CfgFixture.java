package org.mojo.tools.sourcecfg.cfg;

import org.mojo.tools.sourcecfg.AttributedSources;
import org.mojo.tools.sourcecfg.CallResolver;
import org.mojo.tools.sourcecfg.DeclarationIndex;
import org.mojo.tools.sourcecfg.FixtureCompiler;
import org.mojo.tools.sourcecfg.HierarchyIndex;
import org.mojo.tools.sourcecfg.SignatureNamer;
import org.mojo.tools.sourcecfg.SourceSpans;

/** The full front end over one fixture, building method CFGs by --root spec. */
final class CfgFixture {
  private final DeclarationIndex index;
  private final MethodCfgBuilder builder;

  CfgFixture(String fixture) {
    AttributedSources sources = new FixtureCompiler().compile(fixture);
    SignatureNamer namer = new SignatureNamer(sources);
    this.index = new DeclarationIndex(sources, namer);
    this.builder =
        new MethodCfgBuilder(
            new CallResolver(sources, namer, new HierarchyIndex(sources, namer)),
            new SourceSpans(sources),
            new ExceptionTypes(sources, namer));
  }

  MethodCfg cfg(String rootSpec) {
    return builder.build(index.root(rootSpec));
  }
}
