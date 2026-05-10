package tools.bytecode.cli;

import java.util.List;
import java.util.Map;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import tools.bytecode.BytecodeTracer;

@Command(
    name = "reaching-conditions",
    mixinStandardHelpOptions = true,
    description = {
      "Forward path enumeration — DFS from method entry to a sink line.",
      "",
      "Emits one result per distinct path, each containing:",
      "  path_index  — 0-based index of this path",
      "  conditions  — list of branch conditions accumulated on this path",
      "",
      "Condition types:",
      "  explicit     — JIfStmt branch; fields: jimple, source, polarity (true/false)",
      "  implicit_null — field dereference implies non-null; fields: jimple, source,"
          + " polarity (not_null)",
      "",
      "Output: JSON array of path objects."
    })
class ReachingConditionsCommand extends BaseCommand {

  @Option(names = "--class", required = true, description = "Fully-qualified class name")
  String className;

  @Option(names = "--method", required = true, description = "Method name")
  String methodName;

  @Option(names = "--to", required = true, description = "Sink line number")
  int sinkLine;

  @Override
  public void run() {
    try {
      var tracer = new BytecodeTracer(parent.classpath, parent.prefix, null);
      List<Map<String, Object>> result =
          tracer.extractReachingConditions(className, methodName, sinkLine);
      writeOutput(result);
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }
}
