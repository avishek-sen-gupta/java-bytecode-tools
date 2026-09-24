package org.mojo.tools.sourcecfg.graph;

import org.mojo.tools.sourcecfg.AttributedSources;
import org.mojo.tools.sourcecfg.CallResolver;
import org.mojo.tools.sourcecfg.DeclarationIndex;
import org.mojo.tools.sourcecfg.FixtureCompiler;
import org.mojo.tools.sourcecfg.HierarchyIndex;
import org.mojo.tools.sourcecfg.SignatureNamer;
import org.mojo.tools.sourcecfg.SourceSpans;
import org.mojo.tools.sourcecfg.cfg.ExceptionTypes;
import org.mojo.tools.sourcecfg.cfg.MethodCfgBuilder;

final class ProgramFixture {
  private final DeclarationIndex index;
  private final ProgramGraphBuilder builder;

  ProgramFixture(String fixture) {
    AttributedSources sources = new FixtureCompiler().compile(fixture);
    SignatureNamer namer = new SignatureNamer(sources);
    this.index = new DeclarationIndex(sources, namer);
    this.builder =
        new ProgramGraphBuilder(
            index,
            new MethodCfgBuilder(
                new CallResolver(sources, namer, new HierarchyIndex(sources, namer)),
                new SourceSpans(sources),
                new ExceptionTypes(sources, namer)));
  }

  ProgramGraph graph(String rootSpec) {
    return builder.build(index.root(rootSpec));
  }
}
