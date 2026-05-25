package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.UsagesBuilder;
import tools.bytecode.api.AnalysisContext;

public class UsagesHandler implements Handler {

  record UsagesRequest(@JsonProperty("class") String className, String field, String method) {}

  private final AnalysisContext context;

  public UsagesHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    UsagesRequest req = ctx.bodyAsClass(UsagesRequest.class);

    if (req.className() == null) {
      ctx.status(400).json(Map.of("error", "class is required"));
      return;
    }
    boolean hasField = req.field() != null;
    boolean hasMethod = req.method() != null;
    if (hasField == hasMethod) {
      ctx.status(400).json(Map.of("error", "exactly one of 'field' or 'method' must be provided"));
      return;
    }

    var builder = new UsagesBuilder(context.tracer());
    var result =
        hasField
            ? builder.buildForField(req.className(), req.field())
            : builder.buildForMethod(req.className(), req.method());

    ctx.json(result);
  }
}
