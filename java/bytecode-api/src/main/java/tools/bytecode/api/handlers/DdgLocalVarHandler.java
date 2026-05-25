package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.List;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.BidirectionalCallTreeBuilder;
import tools.bytecode.DdgInterCfgArtifactBuilder;
import tools.bytecode.DdgSliceBuilder;
import tools.bytecode.FieldDepEnricher;
import tools.bytecode.api.AnalysisContext;
import tools.bytecode.artifact.ReflectiveTypeResolver;

public class DdgLocalVarHandler implements Handler {

  record DdgLocalVarRequest(
      @JsonProperty("seed_method") String seedMethod,
      @JsonProperty("local_var") String localVar,
      @JsonProperty("unbounded") boolean unbounded,
      @JsonProperty("max_depth") int maxDepth,
      @JsonProperty("max_chains") int maxChains) {}

  private final AnalysisContext context;

  public DdgLocalVarHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    DdgLocalVarRequest req = ctx.bodyAsClass(DdgLocalVarRequest.class);
    if (req.seedMethod() == null || req.seedMethod().isBlank()) {
      ctx.status(400).json(Map.of("error", "seed_method is required"));
      return;
    }
    if (req.localVar() == null || req.localVar().isBlank()) {
      ctx.status(400).json(Map.of("error", "local_var is required"));
      return;
    }
    var tracer = context.tracer();
    FieldDepEnricher enricher =
        req.unbounded()
            ? new FieldDepEnricher((mA, lA, mB, lB) -> true, tracer::resolveMethod)
            : null;
    ReflectiveTypeResolver typeResolver =
        HandlerUtils.buildTypeResolver(tracer.getClasspath(), getClass().getClassLoader());
    var callTree =
        new BidirectionalCallTreeBuilder(tracer)
            .build(req.seedMethod(), req.maxDepth(), req.maxChains());
    var artifact = new DdgInterCfgArtifactBuilder(tracer, enricher, typeResolver).build(callTree);
    var slice = new DdgSliceBuilder().build(artifact, req.seedMethod(), req.localVar());
    ctx.json(
        Map.of(
            "nodes", slice.getOrDefault("nodes", List.of()),
            "edges", slice.getOrDefault("edges", List.of())));
  }
}
