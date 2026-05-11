package tools.bytecode.cli;

import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "reaching-conditions",
    mixinStandardHelpOptions = true,
    description = {
      "Forward path enumeration from method entry to the sink line.",
      "",
      "Emits one result per distinct path, each containing:",
      "  path_index  — 0-based index of this path",
      "  conditions  — list of branch conditions accumulated on this path",
      "",
      "Condition types:",
      "  explicit     — JIfStmt branch; fields: jimple, source, polarity (true/false),"
          + " class, line",
      "  implicit_null — field dereference implies non-null; fields: jimple, source,"
          + " polarity (not_null), class, line",
      "",
      "Output: JSON array of path objects."
    })
class ReachingConditionsCommand extends BaseCommand {

  @Option(names = "--from", required = true, description = "Fully-qualified class name")
  String fromClass;

  @Option(names = "--method", required = true, description = "Method name")
  String method;

  @Option(names = "--to-line", required = true, description = "Sink line number")
  int toLine;

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Override
  public void run() {
    try {
      List<Map<String, Object>> result =
          createTracer().extractReachingConditions(fromClass, method, toLine);
      if (output != null) {
        writeJson(output, result, "Output");
      } else {
        writeStdout(result);
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }
}
