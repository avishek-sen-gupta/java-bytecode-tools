package tools.bytecode.cli;

import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;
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

  @Option(
      names = "--stmt-ast-output",
      description =
          "Write per-statement Jimple AST sidecar JSON here (optional). "
              + "Keyed by stmtId for lookup from CFG statement references.")
  Path stmtAstOutput;

  @Override
  public void run() {
    try {
      long startMs = System.currentTimeMillis();

      System.err.println("[cfg-index] Loading project classes...");
      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefix, callGraphFile);
      Map<String, SootMethod> sigToMethod = indexProjectMethods(tracer);
      System.err.println("[cfg-index] Found " + sigToMethod.size() + " methods with bodies");

      ForwardTracer forwardTracer = new ForwardTracer(tracer);
      Function<String, List<String>> calleeProvider = forwardTracer.buildCalleeProvider();

      System.err.println(
          "[cfg-index] Building CFG index for " + sigToMethod.size() + " methods...");
      Map<String, Object> refIndex = forwardTracer.buildAllCFGs(sigToMethod, calleeProvider);

      Map<String, Object> envelope = new LinkedHashMap<>();
      envelope.put("refIndex", refIndex);

      writeJson(cfgOutput, envelope, "CFG index output");

      if (stmtAstOutput != null) {
        forwardTracer.writeStmtAstSidecar(sigToMethod, stmtAstOutput);
        System.err.println("[cfg-index] Wrote stmt-ast sidecar to " + stmtAstOutput);
      }

      long elapsed = (System.currentTimeMillis() - startMs) / 1000;
      System.err.println(
          "[cfg-index] Done: " + refIndex.size() + " method CFGs in " + elapsed + "s");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private Map<String, SootMethod> indexProjectMethods(BytecodeTracer tracer) {
    return tracer.getProjectClasses().stream()
        .flatMap(cls -> cls.getMethods().stream())
        .filter(SootMethod::hasBody)
        .collect(
            Collectors.toMap(
                m -> m.getSignature().toString(), m -> m, (a, b) -> a, LinkedHashMap::new));
  }
}
