package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import java.nio.file.Files;
import java.nio.file.Path;
import org.mojo.tools.bytecode.CallGraphBuilder;
import org.mojo.tools.bytecode.cli.output.CallGraphJsonWriter;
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
      CallGraphJsonWriter writer = new CallGraphJsonWriter();
      if (output != null) {
        Path parentDir = output.getParent();
        if (parentDir != null) {
          Files.createDirectories(parentDir);
        }
        try (JsonGenerator gen = mapper.createGenerator(output.toFile(), JsonEncoding.UTF8)) {
          writer.write(gen, result);
        }
        System.err.println("Wrote call graph to " + output);
      } else {
        try (JsonGenerator gen = mapper.createGenerator(System.out, JsonEncoding.UTF8)) {
          writer.write(gen, result);
        }
        System.out.println();
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }
}
