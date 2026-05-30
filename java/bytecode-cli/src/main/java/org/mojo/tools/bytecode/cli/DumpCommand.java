package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.Map;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import picocli.CommandLine.Parameters;

@Command(
    name = "dump",
    mixinStandardHelpOptions = true,
    description = "Show all methods in a class with their source line ranges.")
class DumpCommand extends BaseCommand {

  @Parameters(index = "0", description = "Fully qualified class name")
  String className;

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Override
  public void run() {
    try {
      var tracer = createTracer();
      Map<String, Object> result = tracer.dumpLineMap(className);
      if (output != null) {
        writeJson(output, result, "Output");
      } else {
        writeStdout(result);
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }
}
