package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.List;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ForwardCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;

public class FwCallTreeHandler implements Handler {

  record FwCallTreeRequest(
      @JsonProperty("from_class") String fromClass,
      @JsonProperty("from_method") String fromMethod,
      @JsonProperty("patterns") List<String> patterns,
      @JsonProperty("max_depth") int maxDepth) {}

  private final AnalysisContext context;

  public FwCallTreeHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    FwCallTreeRequest req = ctx.bodyAsClass(FwCallTreeRequest.class);
    if (req.fromClass() == null) {
      ctx.status(400).json(Map.of("error", "from_class is required"));
      return;
    }
    if (req.fromMethod() == null) {
      ctx.status(400).json(Map.of("error", "from_method is required"));
      return;
    }
    var result =
        new ForwardCallTreeBuilder(context.tracer())
            .build(
                req.fromClass(),
                req.fromMethod(),
                req.patterns() != null ? req.patterns() : List.of(),
                req.maxDepth());
    ctx.json(result);
  }
}
