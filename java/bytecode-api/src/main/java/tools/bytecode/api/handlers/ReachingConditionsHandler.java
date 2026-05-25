package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.api.AnalysisContext;

public class ReachingConditionsHandler implements Handler {

  record ReachingConditionsRequest(
      @JsonProperty("from_class") String fromClass,
      @JsonProperty("from_method") String fromMethod,
      @JsonProperty("to_line") Integer toLine) {}

  private final AnalysisContext context;

  public ReachingConditionsHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    ReachingConditionsRequest req = ctx.bodyAsClass(ReachingConditionsRequest.class);
    if (req.fromClass() == null) {
      ctx.status(400).json(Map.of("error", "from_class is required"));
      return;
    }
    if (req.fromMethod() == null) {
      ctx.status(400).json(Map.of("error", "from_method is required"));
      return;
    }
    if (req.toLine() == null) {
      ctx.status(400).json(Map.of("error", "to_line is required"));
      return;
    }
    var result =
        context.tracer().extractReachingConditions(req.fromClass(), req.fromMethod(), req.toLine());
    ctx.json(result);
  }
}
