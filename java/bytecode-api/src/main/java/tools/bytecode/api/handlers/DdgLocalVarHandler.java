package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.List;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import tools.bytecode.BidirectionalCallTreeBuilder;
import tools.bytecode.DdgInterCfgArtifactBuilder;
import tools.bytecode.DdgSliceBuilder;
import tools.bytecode.FieldDepEnricher;
import tools.bytecode.api.AnalysisContext;
import tools.bytecode.artifact.ReflectiveTypeResolver;

public class DdgLocalVarHandler implements Handler {

  private static final Logger log = LoggerFactory.getLogger(DdgLocalVarHandler.class);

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
    log.info(
        "[ddg-local-var] seed={} local_var={} max_depth={} max_chains={} unbounded={}",
        req.seedMethod(),
        req.localVar(),
        req.maxDepth(),
        req.maxChains(),
        req.unbounded());

    var tracer = context.tracer();
    FieldDepEnricher enricher =
        req.unbounded()
            ? new FieldDepEnricher((mA, lA, mB, lB) -> true, tracer::resolveMethod)
            : null;
    ReflectiveTypeResolver typeResolver =
        HandlerUtils.buildTypeResolver(tracer.getClasspath(), getClass().getClassLoader());

    long t0 = System.currentTimeMillis();
    var callTree =
        new BidirectionalCallTreeBuilder(tracer)
            .build(req.seedMethod(), req.maxDepth(), req.maxChains());
    @SuppressWarnings("unchecked")
    int nodeCount = ((Map<?, ?>) callTree.get("nodes")).size();
    @SuppressWarnings("unchecked")
    int callCount = ((List<?>) callTree.get("calls")).size();
    log.info(
        "[ddg-local-var] calltree done in {}ms: {} nodes, {} calls",
        System.currentTimeMillis() - t0,
        nodeCount,
        callCount);

    long t1 = System.currentTimeMillis();
    var artifact = new DdgInterCfgArtifactBuilder(tracer, enricher, typeResolver).build(callTree);
    log.info("[ddg-local-var] ddg-inter-cfg done in {}ms", System.currentTimeMillis() - t1);

    long t2 = System.currentTimeMillis();
    var slice = new DdgSliceBuilder().build(artifact, req.seedMethod(), req.localVar());
    log.info("[ddg-local-var] slice done in {}ms", System.currentTimeMillis() - t2);

    ctx.json(
        Map.of(
            "nodes", slice.getOrDefault("nodes", List.of()),
            "edges", slice.getOrDefault("edges", List.of())));
  }
}
