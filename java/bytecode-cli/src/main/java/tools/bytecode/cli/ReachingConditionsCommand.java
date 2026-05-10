package tools.bytecode.cli;

import java.io.IOException;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import tools.bytecode.BytecodeTracer;

@Command(
    name = "reaching-conditions",
    mixinStandardHelpOptions = true,
    description = {
      "Forward path enumeration from method entry to the slice sink.",
      "",
      "Reads a slice envelope (output of ftrace-intra-slice or ftrace-expand-refs)",
      "and derives class, method, and sink line from sliceParams.",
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

  @Option(names = "--input", description = "Read slice envelope from file instead of stdin")
  Path input;

  @Override
  public void run() {
    try {
      Map<String, Object> envelope = readEnvelope();
      @SuppressWarnings("unchecked")
      Map<String, Object> sliceParams = (Map<String, Object>) envelope.get("sliceParams");
      String className = (String) sliceParams.get("fromClass");
      String methodSig = (String) sliceParams.get("method");
      String methodName = parseMethodName(methodSig);
      int sinkLine = (int) sliceParams.get("toLine");

      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefix, null);
      List<Map<String, Object>> result =
          tracer.extractReachingConditions(className, methodName, sinkLine);
      writeOutput(result);
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> readEnvelope() throws IOException {
    if (input != null) {
      return mapper.readValue(input.toFile(), Map.class);
    }
    return mapper.readValue(System.in, Map.class);
  }

  static String parseMethodName(String methodSig) {
    // "<com.example.Foo: void bar(int)>" -> "bar"
    int paren = methodSig.indexOf('(');
    String beforeParen = methodSig.substring(0, paren);
    int lastSpace = beforeParen.lastIndexOf(' ');
    return beforeParen.substring(lastSpace + 1);
  }
}
