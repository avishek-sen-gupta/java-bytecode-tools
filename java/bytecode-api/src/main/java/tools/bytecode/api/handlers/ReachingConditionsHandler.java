package tools.bytecode.api.handlers;

import io.javalin.http.Context;
import io.javalin.http.Handler;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.api.AnalysisContext;

public class ReachingConditionsHandler implements Handler {
  private final AnalysisContext context;

  public ReachingConditionsHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) {
    ctx.status(501).result("not implemented");
  }
}
