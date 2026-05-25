package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.List;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.DdgInterCfgArtifactBuilder;
import tools.bytecode.DdgSliceBuilder;
import tools.bytecode.ForwardCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;

public class DdgVarHandler implements Handler {

  record DdgVarRequest(
      @JsonProperty("entry_class") String entryClass,
      @JsonProperty("entry_method") String entryMethod,
      @JsonProperty("seed_method") String seedMethod,
      @JsonProperty("local_var") String localVar,
      @JsonProperty("unbounded") boolean unbounded) {}

  private final AnalysisContext context;

  public DdgVarHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    DdgVarRequest req = ctx.bodyAsClass(DdgVarRequest.class);
    if (req.entryClass() == null) {
      ctx.status(400).json(Map.of("error", "entry_class is required"));
      return;
    }
    if (req.entryMethod() == null) {
      ctx.status(400).json(Map.of("error", "entry_method is required"));
      return;
    }
    if (req.seedMethod() == null) {
      ctx.status(400).json(Map.of("error", "seed_method is required"));
      return;
    }
    if (req.localVar() == null) {
      ctx.status(400).json(Map.of("error", "local_var is required"));
      return;
    }
    var tracer = context.tracer();
    var callTree =
        new ForwardCallTreeBuilder(tracer).build(req.entryClass(), req.entryMethod(), List.of(), 0);
    var artifact = new DdgInterCfgArtifactBuilder(tracer).build(callTree);
    var slice = new DdgSliceBuilder().build(artifact, req.seedMethod(), req.localVar());
    ctx.json(
        Map.of(
            "nodes", slice.getOrDefault("nodes", List.of()),
            "edges", slice.getOrDefault("edges", List.of())));
  }
}
