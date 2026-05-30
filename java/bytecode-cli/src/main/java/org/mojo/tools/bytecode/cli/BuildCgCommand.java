package org.mojo.tools.bytecode.cli;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.mojo.tools.bytecode.CallGraphBuilder;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "buildcg",
    mixinStandardHelpOptions = true,
    description = {
      "Build the whole-program call graph from compiled .class files.",
      "",
      "Output: JSON map of caller signature → list of callee signatures.",
      "  {\"<Class: ReturnType method(Args)>\": [\"<callee-sig>\", ...], ...}",
      "",
      "The output file is consumed by xtrace (--call-graph) and frames (--call-graph).",
      "Build it once and reuse; rebuild only when classes change."
    })
class BuildCgCommand extends BaseCommand {

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Override
  public void run() {
    try {
      var tracer = createTracer();
      CallGraphBuilder.CallGraphResult result = new CallGraphBuilder(tracer).buildCallGraph();
      Map<String, Object> out = new java.util.LinkedHashMap<>();
      out.put("callees", result.graph());
      out.put("callsites", result.callsites());
      out.put("methodLines", result.methodLines());
      if (output != null) {
        Path parentDir = output.getParent();
        if (parentDir != null) {
          Files.createDirectories(parentDir);
        }
        mapper.writeValue(output.toFile(), out);
        System.err.println("Wrote call graph to " + output);
      } else {
        writeStdout(out);
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }
}
