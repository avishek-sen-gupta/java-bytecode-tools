package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Paths;
import java.util.Arrays;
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
      @JsonProperty("unbounded") boolean unbounded) {}

  private final AnalysisContext context;

  public DdgLocalVarHandler(AnalysisContext context) {
    this.context = context;
  }

  private ReflectiveTypeResolver buildTypeResolver(String classpath) throws Exception {
    URL[] urls =
        Arrays.stream(classpath.split(":"))
            .filter(p -> !p.isBlank())
            .map(
                p -> {
                  try {
                    return Paths.get(p).toUri().toURL();
                  } catch (Exception e) {
                    throw new RuntimeException(e);
                  }
                })
            .toArray(URL[]::new);
    return new ReflectiveTypeResolver(new URLClassLoader(urls, getClass().getClassLoader()));
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    DdgLocalVarRequest req = ctx.bodyAsClass(DdgLocalVarRequest.class);
    if (req.seedMethod() == null) {
      ctx.status(400).json(Map.of("error", "seed_method is required"));
      return;
    }
    if (req.localVar() == null) {
      ctx.status(400).json(Map.of("error", "local_var is required"));
      return;
    }
    var tracer = context.tracer();
    FieldDepEnricher enricher =
        req.unbounded()
            ? new FieldDepEnricher((mA, lA, mB, lB) -> true, tracer::resolveMethod)
            : null;
    ReflectiveTypeResolver typeResolver = buildTypeResolver(tracer.getClasspath());
    var callTree = new BidirectionalCallTreeBuilder(tracer).build(req.seedMethod());
    var artifact = new DdgInterCfgArtifactBuilder(tracer, enricher, typeResolver).build(callTree);
    var slice = new DdgSliceBuilder().build(artifact, req.seedMethod(), req.localVar());
    ctx.json(
        Map.of(
            "nodes", slice.getOrDefault("nodes", List.of()),
            "edges", slice.getOrDefault("edges", List.of())));
  }
}
