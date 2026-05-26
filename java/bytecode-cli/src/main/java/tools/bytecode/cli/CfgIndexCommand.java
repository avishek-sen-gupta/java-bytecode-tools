package tools.bytecode.cli;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;
import sootup.java.core.JavaSootClass;
import tools.bytecode.BytecodeTracer;
import tools.bytecode.ForwardTracer;

@Command(
    name = "cfg-index",
    mixinStandardHelpOptions = true,
    description = {
      "Whole-program CFG index — dumps a full MethodCFG for every project method.",
      "",
      "Unlike xtrace, there is no entry point and no DFS filtering. Every method",
      "with a body is included. Callees in the project are marked as ref leaves;",
      "callees outside the project are marked as filtered leaves.",
      "",
      "Output envelope: {\"refIndex\": {\"<sig>\": <body>, ...}}",
      "  No 'trace' key is emitted.",
    })
class CfgIndexCommand extends BaseCommand {

  @Option(names = "--call-graph", required = true, description = "Path to call graph JSON file")
  Path callGraphFile;

  @Option(names = "--cfg-output", required = true, description = "Write CFG index JSON here")
  Path cfgOutput;

  @Override
  public void run() {
    try {
      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefix, callGraphFile);
      Map<String, SootMethod> sigToMethod = indexProjectMethods(tracer);
      System.err.println("Methods: " + sigToMethod.size());

      Function<String, List<String>> calleeProvider = loadCalleeProvider(tracer);

      Map<String, Object> refIndex =
          new ForwardTracer(tracer).buildAllCFGs(sigToMethod, calleeProvider);

      Map<String, Object> envelope = new LinkedHashMap<>();
      envelope.put("refIndex", refIndex);

      writeJson(cfgOutput, envelope, "CFG index output");
      System.err.println("Done: " + refIndex.size() + " method CFGs");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }

  private Map<String, SootMethod> indexProjectMethods(BytecodeTracer tracer) {
    Map<String, SootMethod> sigToMethod = new LinkedHashMap<>();
    for (JavaSootClass cls : tracer.getProjectClasses()) {
      for (SootMethod method : cls.getMethods()) {
        if (method.hasBody()) {
          sigToMethod.put(method.getSignature().toString(), method);
        }
      }
    }
    return sigToMethod;
  }

  private Function<String, List<String>> loadCalleeProvider(BytecodeTracer tracer)
      throws IOException {
    Path cgCache = tracer.getCallGraphCache();
    if (cgCache != null && Files.exists(cgCache)) {
      System.err.println("Loading call graph from " + cgCache + "...");
      ObjectMapper cgMapper = new ObjectMapper();
      @SuppressWarnings("unchecked")
      Map<String, Object> raw = cgMapper.readValue(cgCache.toFile(), Map.class);
      @SuppressWarnings("unchecked")
      Map<String, List<String>> cg =
          raw.containsKey("callees")
              ? (Map<String, List<String>>) raw.get("callees")
              : (Map<String, List<String>>) (Map<?, ?>) raw;
      System.err.println("Loaded " + cg.size() + " caller entries");
      return sig -> cg.getOrDefault(sig, List.of());
    }
    return tracer::computeCallees;
  }
}
