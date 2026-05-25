package tools.bytecode.api;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import io.javalin.Javalin;
import io.javalin.json.JavalinJackson;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import tools.bytecode.BytecodeTracer;
import tools.bytecode.api.handlers.*;

@Command(name = "bytecode-api", mixinStandardHelpOptions = true)
public class ApiServer implements Runnable {

  @Option(names = "--classpath", required = true, description = "Colon-separated classpath")
  String classpath;

  @Option(names = "--prefix", description = "Class prefix filter")
  String prefix = "";

  @Option(names = "--port", description = "HTTP port (default: 8080)")
  int port = 8080;

  public static final ObjectMapper MAPPER =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  public static Javalin create(AnalysisContext context) {
    return Javalin.create(cfg -> cfg.jsonMapper(new JavalinJackson(MAPPER, true)))
        .post("/ftrace", new FtraceHandler(context))
        .post("/fw-calltree", new FwCallTreeHandler(context))
        .post("/rev-calltree", new RevCallTreeHandler(context))
        .post("/ddg-local-var-scoped", new DdgLocalVarScopedHandler(context))
        .post("/ddg-local-var", new DdgLocalVarHandler(context))
        .post("/reaching-conditions", new ReachingConditionsHandler(context))
        .post("/usages", new UsagesHandler(context));
  }

  @Override
  public void run() {
    System.out.println("Loading SootUp from classpath: " + classpath);
    var tracer = new BytecodeTracer(classpath, prefix, null);
    var context = new AnalysisContext(tracer);
    create(context).start(port);
    System.out.println("API server started on port " + port);
  }

  public static void main(String[] args) {
    new CommandLine(new ApiServer()).execute(args);
  }
}
