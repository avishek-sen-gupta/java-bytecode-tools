package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.LinkedHashMap;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.ForwardTracer;
import tools.bytecode.TraceInterSlicer;
import tools.bytecode.TraceIntraSlicer;
import tools.bytecode.TraceRefExpander;
import tools.bytecode.api.AnalysisContext;

public class FtraceHandler implements Handler {

  record FtraceRequest(
      @JsonProperty("from_class") String fromClass,
      @JsonProperty("from_method") String fromMethod,
      @JsonProperty("from_line") Integer fromLine,
      @JsonProperty("to_line") Integer toLine,
      @JsonProperty("to_class") String toClass,
      @JsonProperty("expand_refs") boolean expandRefs) {}

  private final AnalysisContext context;

  public FtraceHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    FtraceRequest req = ctx.bodyAsClass(FtraceRequest.class);

    if (req.fromClass() == null) {
      ctx.status(400).json(Map.of("error", "from_class is required"));
      return;
    }
    if (req.fromMethod() == null && req.fromLine() == null) {
      ctx.status(400).json(Map.of("error", "from_method or from_line is required"));
      return;
    }
    if (req.toLine() != null && req.toClass() != null) {
      ctx.status(400).json(Map.of("error", "to_line and to_class are mutually exclusive"));
      return;
    }

    var tracer = context.tracer();
    var ft = new ForwardTracer(tracer);
    var artifacts =
        req.fromMethod() != null
            ? ft.traceForwardArtifacts(req.fromClass(), req.fromMethod(), null)
            : ft.traceForwardArtifacts(req.fromClass(), req.fromLine(), null);

    Map<String, Object> envelope = new LinkedHashMap<>(artifacts.cfg());

    if (req.toClass() != null) {
      envelope = new TraceInterSlicer().slice(envelope, req.toClass(), 0);
    }
    if (req.toLine() != null && req.fromLine() != null) {
      envelope =
          new TraceIntraSlicer().slice(envelope, req.fromClass(), req.fromLine(), req.toLine());
    }
    if (req.expandRefs()) {
      envelope = new TraceRefExpander().expand(envelope);
    }

    ctx.json(envelope);
  }
}
