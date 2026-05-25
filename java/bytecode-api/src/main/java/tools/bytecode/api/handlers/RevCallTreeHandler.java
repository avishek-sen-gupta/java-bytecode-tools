package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ReverseCallTreeBuilder;
import tools.bytecode.api.AnalysisContext;

public class RevCallTreeHandler implements Handler {

  record RevCallTreeRequest(
      @JsonProperty("to_class") String toClass,
      @JsonProperty("to_method") String toMethod,
      @JsonProperty("from_class") String fromClass,
      @JsonProperty("from_line") int fromLine,
      @JsonProperty("max_depth") int maxDepth,
      @JsonProperty("max_chains") int maxChains) {}

  private final AnalysisContext context;

  public RevCallTreeHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    RevCallTreeRequest req = ctx.bodyAsClass(RevCallTreeRequest.class);
    if (req.toClass() == null) {
      ctx.status(400).json(Map.of("error", "to_class is required"));
      return;
    }
    if (req.toMethod() == null) {
      ctx.status(400).json(Map.of("error", "to_method is required"));
      return;
    }
    var result =
        new ReverseCallTreeBuilder(context.tracer())
            .build(
                req.toClass(),
                req.toMethod(),
                req.fromClass(),
                req.fromLine(),
                req.maxDepth(),
                req.maxChains());
    ctx.json(result);
  }
}
