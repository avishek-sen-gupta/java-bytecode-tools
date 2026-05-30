package org.mojo.tools.bytecode.cli;

import java.io.IOException;
import java.nio.file.Path;
import org.mojo.tools.bytecode.DdgSliceBuilder;
import org.mojo.tools.bytecode.artifact.Artifact;
import org.mojo.tools.bytecode.output.DdgSlice;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "ddg-slice",
    mixinStandardHelpOptions = true,
    description = {
      "Perform a backward interprocedural data dependency slice on a ddg-inter-cfg artifact.",
      "Input: stdin by default, or --input <file>",
      "Output: stdout by default, or --output <file>"
    })
class DdgSliceCommand extends BaseCommand {

  @Option(names = "--input", description = "Read ddg-inter-cfg JSON from file instead of stdin")
  Path input;

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(names = "--method", required = true, description = "Seed method signature")
  String method;

  @Option(names = "--local-var", required = true, description = "Seed Jimple local variable name")
  String localVar;

  @Override
  public void run() {
    try {
      Artifact artifact = readArtifact();
      DdgSlice result = new DdgSliceBuilder().build(artifact, method, localVar);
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

  private Artifact readArtifact() throws IOException {
    if (input != null) {
      return mapper.readValue(input.toFile(), Artifact.class);
    }
    return mapper.readValue(System.in, Artifact.class);
  }
}
